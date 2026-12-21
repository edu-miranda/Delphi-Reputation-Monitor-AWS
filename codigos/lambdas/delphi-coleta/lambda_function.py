import json, os, re, urllib.parse, urllib.request, boto3
from datetime import datetime, timedelta, timezone

sm = boto3.client('secretsmanager')
s3 = boto3.client('s3')

# A Lambda roda em UTC. As 22h de Brasilia ja e o dia seguinte la.
BRASILIA = timezone(timedelta(hours=-3))


def hoje():
    return datetime.now(BRASILIA).strftime('%Y-%m-%d')


def buscar(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)


def normalizar(t):
    return re.sub(r'[^a-z0-9 ]', '', (t or '').lower()).strip()


def lambda_handler(event, context):
    seg = json.loads(sm.get_secret_value(SecretId=os.environ['SEGREDO'])['SecretString'])
    termo = urllib.parse.quote(event['termo'])
    data = event.get('data') or hoje()
    fonte = 'gnews'

    try:
        d = buscar(f"https://gnews.io/api/v4/search?q={termo}"
                   f"&max=10&apikey={seg['apikey']}")
        brutos = d.get('articles', [])
    except Exception as e:
        print(f"GNews falhou ({e}); usando a fonte reserva")
        fonte = 'newsapi'
        d = buscar(f"https://newsapi.org/v2/everything?q={termo}"
                   f"&pageSize=10&apiKey={seg['apikey_reserva']}")
        brutos = d.get('articles', [])

    # Releases sindicalizados aparecem varias vezes em veiculos diferentes.
    vistos, artigos = set(), []
    for a in brutos:
        chave = normalizar(a.get('title'))
        if not chave or chave in vistos:
            continue
        vistos.add(chave)
        # CONTEUDO EXTERNO: so viaja como dado. Nunca vira instrucao para o modelo.
        artigos.append({'titulo': a.get('title') or '',
                        'empresa': event['empresa'],
                        'texto': a.get('description') or '',
                        'fonte': (a.get('source') or {}).get('name', ''),
                        'url': a.get('url') or ''})

    # JSON Lines: um objeto por linha. E o formato que Glue e Athena leem.
    corpo = "\n".join(json.dumps(a, ensure_ascii=False) for a in artigos)
    s3.put_object(Bucket=os.environ['BUCKET'],
                  Key=f"bruto/noticias/data={data}/{event['empresa']}.json",
                  Body=corpo.encode('utf-8'))

    print(f"Fonte: {fonte} | coletados: {len(brutos)} | unicos: {len(artigos)}")
    return {'empresa': event['empresa'], 'termo': event['termo'],
            'data': data, 'origem': 'noticia',
            'quantidade': len(artigos), 'coletados': len(brutos),
            'fonte': fonte, 'artigos': artigos}
