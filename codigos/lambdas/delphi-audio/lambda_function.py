import os, boto3

polly = boto3.client('polly')
s3 = boto3.client('s3')

# Camila no motor generativo: conversacional, com entonacao de pessoa.
# Ganhou suporte generativo em nov/2025 e roda em us-east-1.
VOZ = 'Camila'
LIMITE = 2900   # caracteres por chamada


def lambda_handler(event, context):
    # Dia sem novidade nao merece MP3 novo: seria o mesmo audio do dia anterior.
    if not event.get('novas'):
        print('nada novo hoje; audio nao gerado')
        return {**event, 'audio': None}

    texto = (event.get('resumo') or '').strip()
    if not texto:
        raise ValueError('Sem texto para narrar')

    r = polly.synthesize_speech(Text=texto[:LIMITE],
                                VoiceId=VOZ,
                                Engine='generative',
                                OutputFormat='mp3')

    chave = f"boletim/{event['empresa']}/{event['data']}.mp3"
    s3.put_object(Bucket=os.environ['BUCKET_AUDIO'],
                  Key=chave,
                  Body=r['AudioStream'].read(),
                  ContentType='audio/mpeg')

    print(f"{chave} | {len(texto)} caracteres narrados por {VOZ} (generativo)")

    return {**event, 'audio': chave}
