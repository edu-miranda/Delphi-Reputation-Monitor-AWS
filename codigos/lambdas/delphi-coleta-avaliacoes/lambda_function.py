import json, os, urllib.parse, urllib.request, boto3
from datetime import datetime, timedelta, timezone

sm = boto3.client('secretsmanager')
s3 = boto3.client('s3')

# A nota ja e o sentimento. Isso nao precisa de IA nenhuma.
MAPA = {1: 'NEGATIVO', 2: 'NEGATIVO', 3: 'NEUTRO', 4: 'POSITIVO', 5: 'POSITIVO'}

# A Lambda roda em UTC. As 22h de Brasilia ja e o dia seguinte la.
BRASILIA = timezone(timedelta(hours=-3))


def hoje():
    return datetime.now(BRASILIA).strftime('%Y-%m-%d')


def buscar(url):
    with urllib.request.urlopen(url, timeout=20) as r:
        return json.load(r)


def lambda_handler(event, context):
    seg = json.loads(sm.get_secret_value(SecretId=os.environ['SEGREDO'])['SecretString'])
    data = event.get('data') or hoje()
    url = ('https://serpapi.com/search.json?engine=google_maps_reviews'
           f"&place_id={urllib.parse.quote(event['place_id'])}"
           f"&sort_by=newestFirst&num=60&hl=pt-br"
           f"&api_key={seg['apikey_serpapi']}")

    d = buscar(url)
    info = d.get('place_info') or {}
    vistos, avaliacoes = set(), []
    contagem = {'POSITIVO': 0, 'NEGATIVO': 0, 'NEUTRO': 0}
    estrelas = {1: 0, 2: 0, 3: 0, 4: 0, 5: 0}

    for r in d.get('reviews', []):
        rid = r.get('review_id')
        if not rid or rid in vistos:
            continue
        vistos.add(rid)
        nota = int(r.get('rating') or 0)
        if nota in MAPA:
            contagem[MAPA[nota]] += 1
            estrelas[nota] += 1
        # CONTEUDO EXTERNO: so viaja como dado. Nunca vira instrucao para o modelo.
        avaliacoes.append({'id': rid, 'nota': nota,
                           'empresa': event['empresa'],
                           'titulo': f"Avaliacao de {nota} estrelas",
                           'texto': r.get('snippet') or '',
                           'fonte': 'google_maps',
                           'data_avaliacao': r.get('iso_date') or ''})

    soma = sum(n * q for n, q in estrelas.items())
    qtd = sum(estrelas.values())
    nota_amostra = round(soma / qtd, 2) if qtd else 0

    # JSON Lines: um objeto por linha. E o formato que Glue e Athena leem.
    corpo = "\n".join(json.dumps(a, ensure_ascii=False) for a in avaliacoes)
    s3.put_object(Bucket=os.environ['BUCKET'],
                  Key=f"bruto/avaliacoes/data={data}/{event['empresa']}.json",
                  Body=corpo.encode('utf-8'))

    print(f"{info.get('title', '')} | historico {info.get('rating')} de "
          f"{info.get('reviews')} | amostra {nota_amostra} de {qtd}: "
          f"+{contagem['POSITIVO']} -{contagem['NEGATIVO']} ={contagem['NEUTRO']}")

    return {'empresa': event['empresa'], 'place_id': event['place_id'],
            'data': data, 'origem': 'avaliacao',
            'quantidade': len(avaliacoes),
            'nota_amostra': nota_amostra,
            'nota_google': info.get('rating'),
            'total_google': info.get('reviews'),
            'contagem': contagem, 'estrelas': estrelas,
            'artigos': avaliacoes}
