#!/usr/bin/env bash
# Implanta o Delphi inteiro, na ordem de dependencia.
#
#   EMAIL=voce@exemplo.com ./implantar.sh
#   PROJETO=delphi2 EMAIL=voce@exemplo.com ./implantar.sh    # copia de teste ao lado
#
# Roda duas vezes a pilha do painel: a primeira cria a distribuicao, a segunda
# ensina o Cognito a devolver o usuario para ela.

set -euo pipefail

PROJETO="${PROJETO:-delphi}"
REGIAO="${REGIAO:-us-east-1}"
EMAIL="${EMAIL:?defina EMAIL=voce@exemplo.com}"

CONTA="$(aws sts get-caller-identity --query Account --output text)"
ARTEFATOS="${ARTEFATOS:-$PROJETO-artefatos-$CONTA}"
AQUI="$(cd "$(dirname "$0")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "projeto $PROJETO | conta $CONTA | regiao $REGIAO"

# O bucket de artefatos guarda o codigo zipado das funcoes. Precisa existir
# antes da primeira pilha, por isso e criado aqui e nao em template.
if ! aws s3api head-bucket --bucket "$ARTEFATOS" 2>/dev/null; then
  echo "criando bucket de artefatos $ARTEFATOS"
  aws s3 mb "s3://$ARTEFATOS" --region "$REGIAO"
  aws s3api put-public-access-block --bucket "$ARTEFATOS" \
    --public-access-block-configuration \
    'BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true'
fi

subir () {
  local arq="$1"; shift
  local pilha="$PROJETO-${arq%%-*}"
  echo
  echo "=== $arq  ->  pilha $pilha ==="
  aws cloudformation package \
    --template-file "$AQUI/$arq" \
    --s3-bucket "$ARTEFATOS" \
    --s3-prefix "$PROJETO" \
    --output-template-file "$TMP/$arq" \
    --region "$REGIAO" >/dev/null
  aws cloudformation deploy \
    --template-file "$TMP/$arq" \
    --stack-name "$pilha" \
    --capabilities CAPABILITY_NAMED_IAM \
    --region "$REGIAO" \
    --no-fail-on-empty-changeset \
    --parameter-overrides "Projeto=$PROJETO" "$@"
}

saida () {
  aws cloudformation describe-stacks --stack-name "$1" --region "$REGIAO" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text
}

subir 00-fundacao.yaml     "EmailAlertas=$EMAIL"
subir 01-coleta.yaml
subir 02-analise.yaml
subir 03-orquestracao.yaml
subir 04-painel.yaml
subir 05-analitica.yaml
subir 06-operacao.yaml     "EmailAlertas=$EMAIL"

DOMINIO="$(saida "$PROJETO-04" DominioPainel)"
echo
echo "=== segunda passada no painel, agora com o dominio ==="
subir 04-painel.yaml "UrlPainel=https://$DOMINIO/"

echo
echo "-------------------------------------------------------------"
echo " Painel:    https://$DOMINIO"
echo " Cognito:   $(saida "$PROJETO-04" DominioCognito)"
echo " Client ID: $(saida "$PROJETO-04" ClienteId)"
echo "-------------------------------------------------------------"
echo
echo "Falta fazer a mao (veja o README desta pasta):"
echo "  1. preencher as chaves de API no segredo $PROJETO/apis"
echo "  2. cadastrar as empresas na tabela $PROJETO-historico"
echo "  3. criar o usuario do painel no Cognito"
echo "  4. confirmar a assinatura do SNS pelo e-mail"
echo "  5. ajustar CFG no codigos/painel/index.html e subir no bucket do painel"
