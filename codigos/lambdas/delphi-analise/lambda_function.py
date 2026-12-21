import math, os, boto3
from collections import defaultdict
from decimal import Decimal

tr = boto3.client('translate')
co = boto3.client('comprehend')
tabela = boto3.resource('dynamodb').Table(os.environ['TABELA'])

# ORGANIZATION e BRAND sao o SUJEITO da avaliacao, nao o que melhorar.
TIPOS = {'ATTRIBUTE', 'FACILITY', 'COMMERCIAL_ITEM', 'OTHER'}

# Pronomes e genericos que o Comprehend devolve por correferencia.
# Em singular: o rotulo ja chega normalizado aqui.
VAZIOS = {'they', 'it', 'them', 'this', 'that', 'there', 'here', 'he', 'she',
          'we', 'you', 'everything', 'everyone', 'thing', 'one', 'some', 'all',
          'who', 'which', 'place', 'establishment', 'store', 'market',
          'supermarket', 'hypermarket', 'carrefour', 'point', 'lot', 'time',
          'way', 'unit', 'size', 'item'}

Z = 1.96           # 95% de confianca
MEDIA_SETOR = 4.2  # media do varejo alimentar
MINIMO = 20        # volume a partir do qual a nota da loja domina
EXEMPLOS = 4       # trechos reais guardados por aspecto
TRECHO = 220       # caracteres de cada trecho


def nota_ajustada(media_local, n):
    """Puxa a media para o centro quando ha poucas avaliacoes."""
    return (n * media_local + MINIMO * MEDIA_SETOR) / (n + MINIMO)


def piso_confianca(positivas, total):
    """Piso de satisfacao que a amostra sustenta, com 95% de confianca."""
    if total == 0:
        return 0.0
    p = positivas / total
    centro = p + Z * Z / (2 * total)
    margem = Z * math.sqrt(p * (1 - p) / total + Z * Z / (4 * total * total))
    return max(0.0, (centro - margem) / (1 + Z * Z / total))


def singular(p):
    """price/prices e boxes/box sao o mesmo assunto em duas linhas."""
    if p.endswith('ies') and len(p) > 4:
        return p[:-3] + 'y'
    if p.endswith('ves'):
        return p[:-3] + 'f'
    if p.endswith(('xes', 'ses', 'ches', 'shes')):
        return p[:-2]
    if p.endswith('s') and not p.endswith(('ss', 'us', 'is')):
        return p[:-1]
    return p


def analisar(texto):
    """Devolve SO os assuntos citados. O sentimento vem da estrela, nao daqui."""
    en = tr.translate_text(Text=texto[:9000],
                           SourceLanguageCode='auto',
                           TargetLanguageCode='en')['TranslatedText']
    # Targeted Sentiment so aceita ingles. Limite de 5 KB por chamada.
    r = co.detect_targeted_sentiment(Text=en[:4900], LanguageCode='en')
    achados = []
    for ent in r['Entities']:
        mencoes = [m for m in ent['Mentions'] if m['Type'] in TIPOS]
        if not mencoes:
            continue
        # A primeira mencao costuma ser pronome; a mais longa e a descritiva
        m = max(mencoes, key=lambda x: len(x['Text']))
        rotulo = singular(m['Text'].lower().strip())
        if len(rotulo) < 3 or rotulo in VAZIOS:
            continue
        achados.append((rotulo, m['Type']))
    return achados


def lambda_handler(event, context):
    chave = event['empresa']
    data = event['data']
    origem = event.get('origem', 'noticia')
    contagem = defaultdict(lambda: defaultdict(int))
    exemplos = defaultdict(list)
    tipos = {}

    for a in event['artigos']:
        texto = f"{a['titulo']}. {a['texto']}".strip()
        if len(texto) < 25:          # avaliacao so com estrela, sem texto
            continue
        # A ESTRELA e a verdade sobre o sentimento; o Comprehend da so o ASSUNTO.
        nota = int(a.get('nota') or 0)
        voto = ('NEGATIVE' if 0 < nota <= 2 else
                'POSITIVE' if nota >= 4 else 'NEUTRAL')
        # Um cliente que repete a palavra conta uma vez, nao tres.
        vistos = set()
        for aspecto, tipo in analisar(texto):
            if aspecto in vistos:
                continue
            vistos.add(aspecto)
            contagem[aspecto][voto] += 1
            tipos[aspecto] = tipo
            # O painel mostra a frase de quem reclamou, nao so o numero.
            exemplos[aspecto].append({'voto': voto,
                                      'nota': nota,
                                      'texto': a['texto'][:TRECHO] or texto[:TRECHO]})

    for aspecto, sent in contagem.items():
        # Reclamacao primeiro: e dela que sai a acao.
        trechos = sorted(exemplos[aspecto],
                         key=lambda e: 0 if e['voto'] == 'NEGATIVE' else 1)
        tabela.put_item(Item={
            'termo': chave,
            'data_aspecto': f"{data}#{origem}#{aspecto}",
            'data': data,
            'aspecto': aspecto,
            'tipo': tipos.get(aspecto, ''),
            'positivo': sent.get('POSITIVE', 0),
            'negativo': sent.get('NEGATIVE', 0),
            'neutro': sent.get('NEUTRAL', 0),
            'total': sum(sent.values()),
            'exemplos': trechos[:EXEMPLOS],
        })

    item = {'termo': chave, 'data_aspecto': f"{data}#{origem}#_dia_", 'data': data,
            'origem': origem, 'aspectos': len(contagem)}

    if origem == 'avaliacao':
        # A contagem vem das estrelas, nao da IA
        c = event.get('contagem') or {}
        pos, neg, neu = c.get('POSITIVO', 0), c.get('NEGATIVO', 0), c.get('NEUTRO', 0)
        total = pos + neg + neu
        crua = float(event.get('nota_amostra') or 0)
        piso = piso_confianca(pos, total)
        ajust = nota_ajustada(crua, total) if total else 0.0
        conf = 'baixa' if total < 10 else ('media' if total < 50 else 'alta')

        item.update({
            'avaliacoes': total,
            'positivas': pos, 'negativas': neg, 'neutras': neu,
            # DynamoDB nao aceita float: tudo que e decimal vira Decimal
            'nota_crua': Decimal(str(round(crua, 2))),
            'nota_ajustada': Decimal(str(round(ajust, 2))),
            'nota_google': Decimal(str(event.get('nota_google') or 0)),
            'total_google': event.get('total_google') or 0,
            'piso_confianca': Decimal(str(round(piso, 4))),
            'confianca': conf,
            'estrelas': {str(k): v for k, v in (event.get('estrelas') or {}).items()},
        })
        print(f"{chave} {data} | {total} avaliacoes: +{pos} -{neg} ={neu} | "
              f"google {item['nota_google']} | amostra {crua:.2f} -> {ajust:.2f} | "
              f"piso {piso:.0%} | confianca {conf} | {len(contagem)} aspectos")
    else:
        item['noticias'] = event.get('quantidade', 0)
        item['coletados'] = event.get('coletados', 0)
        item['fonte'] = event.get('fonte', '')
        # Quantos veiculos publicaram o mesmo release
        veiculos = defaultdict(int)
        for a in event['artigos']:
            if a.get('fonte'):
                veiculos[a['fonte']] += 1
        item['veiculos'] = dict(sorted(veiculos.items(), key=lambda kv: -kv[1])[:12])
        print(f"{chave} {data} | {item['noticias']} noticias unicas de "
              f"{item['coletados']} coletadas | {len(veiculos)} veiculos | "
              f"{len(contagem)} aspectos")

    tabela.put_item(Item=item)

    piores = sorted(contagem.items(), key=lambda kv: -kv[1].get('NEGATIVE', 0))[:5]
    melhorar = [a for a, sv in piores if sv.get('NEGATIVE', 0)]
    print(f"melhorar: {melhorar}")

    return {'termo': chave, 'data': data, 'origem': origem,
            'aspectos': len(contagem), 'melhorar': melhorar,
            'artigos': event['artigos'],
            'quantidade': event.get('quantidade', 0)}
