import json, os, boto3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal
from boto3.dynamodb.conditions import Key

tabela = boto3.resource('dynamodb').Table(os.environ['TABELA'])
s3 = boto3.client('s3')
tr = boto3.client('translate')

BRUTO = os.environ['BUCKET_BRUTO']
LIMITE = 150     # frases traduzidas por chamada; o resto cai na proxima visita
TETO = 200       # a frase vira chave de ordenacao: nao pode ser longa


def limpar(o):
    """DynamoDB devolve Decimal; JSON nao sabe serializar."""
    if isinstance(o, Decimal):
        return int(o) if o % 1 == 0 else float(o)
    if isinstance(o, dict):
        return {k: limpar(v) for k, v in o.items()}
    if isinstance(o, list):
        return [limpar(v) for v in o]
    return o


def responder(codigo, corpo):
    return {'statusCode': codigo,
            'headers': {'Content-Type': 'application/json; charset=utf-8',
                        'Cache-Control': 'no-store'},
            'body': json.dumps(limpar(corpo), ensure_ascii=False)}


# ---------------------------------------------------------------- leitura

def empresas():
    """Uma fonte de verdade so: os mesmos itens que o Step Functions le."""
    r = tabela.query(KeyConditionExpression=Key('termo').eq('_config')
                     & Key('data_aspecto').begins_with('empresa#'))
    saida = []
    for i in r['Items']:
        ident = i['data_aspecto'].split('#', 1)[1]
        saida.append({'id': ident, 'nome': i.get('nome') or ident})
    return saida


def brutos(pasta, empresa, data):
    """O texto das avaliacoes e noticias vive no S3; no DynamoDB so o agregado."""
    if not data:
        return []
    chave = f"bruto/{pasta}/data={data}/{empresa}.json"
    try:
        corpo = s3.get_object(Bucket=BRUTO, Key=chave)['Body'].read().decode('utf-8')
    except Exception as e:
        print(f"sem bruto em {chave}: {e}")
        return []
    # JSON Lines: um objeto por linha.
    return [json.loads(l) for l in corpo.splitlines() if l.strip()]


def dados(cfg):
    empresa = cfg['id']
    r = tabela.query(KeyConditionExpression=Key('termo').eq(empresa),
                     ScanIndexForward=False)   # mais recente primeiro
    dias, aspectos, marcas = [], [], {}
    for i in r['Items']:
        ch = i['data_aspecto']
        if ch.startswith('marca#'):
            marcas[ch[6:]] = i.get('estado')
        elif ch.endswith('#_dia_'):
            dias.append(i)
        else:
            aspectos.append(i)

    hoje = dias[0] if dias else None
    data = hoje['data'] if hoje else None
    origem = hoje.get('origem', 'noticia') if hoje else 'noticia'
    pasta = 'avaliacoes' if origem == 'avaliacao' else 'noticias'

    return {'empresa': empresa,
            'nome': cfg.get('nome') or empresa,
            'origem': origem,
            'hoje': hoje,
            'historico': dias[:30],
            'aspectos': [a for a in aspectos if a['data'] == data],
            'itens': brutos(pasta, empresa, data),
            'marcas': marcas}


# ---------------------------------------------------------------- escrita

def marcar(corpo):
    """Checklist de 'visto' e 'resolvido', um item por avaliacao ou noticia."""
    estado = corpo.get('estado')
    chave = {'termo': corpo['empresa'], 'data_aspecto': f"marca#{corpo['id']}"}
    if estado in (None, '', 'nenhum'):
        tabela.delete_item(Key=chave)
    else:
        tabela.put_item(Item={**chave, 'estado': estado,
                              'atualizado': datetime.now(timezone.utc).isoformat()})
    return {'id': corpo['id'], 'estado': estado}


# ---------------------------------------------------------------- traducao

def lote(idioma, origem, marca, itens):
    """Traduz o que falta e guarda na propria tabela.
    A segunda visita no mesmo idioma nao chama o Translate nenhuma vez."""
    itens = [t for t in dict.fromkeys(itens) if t.strip() and len(t) <= TETO]
    if not itens:
        return {}

    prefixo = f"{idioma}#{marca}#"
    r = tabela.query(KeyConditionExpression=Key('termo').eq('_traducao')
                     & Key('data_aspecto').begins_with(prefixo))
    cache = {i['data_aspecto'][len(prefixo):]: i['texto'] for i in r['Items']}

    faltam = [t for t in itens if t not in cache][:LIMITE]
    if faltam:
        def chamar(t):
            d = tr.translate_text(Text=t, SourceLanguageCode=origem,
                                  TargetLanguageCode=idioma)
            return t, d['TranslatedText']

        with ThreadPoolExecutor(max_workers=8) as pool:
            novos = dict(pool.map(chamar, faltam))
        with tabela.batch_writer() as escrita:
            for a, b in novos.items():
                escrita.put_item(Item={'termo': '_traducao',
                                       'data_aspecto': prefixo + a,
                                       'texto': b})
        cache.update(novos)
        print(f"{idioma}: {len(novos)} traduzidos, {len(itens) - len(novos)} em cache")

    return {t: cache[t] for t in itens if t in cache}


def traduzir(corpo):
    """A tela nasce em portugues; os rotulos de aspecto nascem em ingles."""
    idioma = (corpo.get('idioma') or 'pt').lower()[:2]
    return {
        # rotulo em ingles sempre vira o idioma de quem abre, portugues incluso
        'rotulos': lote(idioma, 'en', 'r', corpo.get('rotulos') or []),
        'textos': {} if idioma == 'pt'
                  else lote(idioma, 'pt', 't', corpo.get('textos') or []),
    }


# ---------------------------------------------------------------- entrada

ACOES = {'marcar': marcar, 'traduzir': traduzir}


def lambda_handler(event, context):
    metodo = event.get('requestContext', {}).get('http', {}).get('method', 'GET')
    try:
        if metodo.upper() == 'POST':
            corpo = json.loads(event.get('body') or '{}')
            acao = ACOES.get(corpo.get('acao'))
            if not acao:
                return responder(400, {'erro': 'acao desconhecida'})
            return responder(200, acao(corpo))

        lista = empresas()
        return responder(200, {'empresas': [e['id'] for e in lista],
                               'dados': [dados(e) for e in lista]})

    except Exception as e:
        print(f"erro: {e}")
        return responder(500, {'erro': 'falha ao consultar'})
