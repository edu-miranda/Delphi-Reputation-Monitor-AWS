#!/usr/bin/env bash
# Derruba um ambiente inteiro do Delphi, inclusive os recursos marcados para
# sobreviver a exclusao da pilha.
#
#   PROJETO=delphi2 ./derrubar.sh
#
# RECUSA rodar contra o projeto principal. Para derrubar o de producao, use
# PERMITIR_PRINCIPAL=sim - e leia duas vezes antes.

set -euo pipefail

PROJETO="${PROJETO:?defina PROJETO=delphi2}"
REGIAO="${REGIAO:-us-east-1}"
CONTA="$(aws sts get-caller-identity --query Account --output text)"

if [ "$PROJETO" = "delphi" ] && [ "${PERMITIR_PRINCIPAL:-nao}" != "sim" ]; then
  echo "RECUSADO: '$PROJETO' e o projeto principal." >&2
  echo "Se e isso mesmo que voce quer, rode com PERMITIR_PRINCIPAL=sim." >&2
  exit 1
fi

cat <<AVISO

Isto vai APAGAR PERMANENTEMENTE, na conta $CONTA, regiao $REGIAO:

  - as 7 pilhas $PROJETO-00 a $PROJETO-06
  - os buckets $PROJETO-bruto / audio / painel / trilha / athena / artefatos,
    com todo o conteudo e todas as versoes
  - a tabela $PROJETO-historico e todo o historico nela
  - o cofre de backup $PROJETO-cofre e os pontos de recuperacao
  - o grupo de usuarios do Cognito
  - a chave do KMS (exclusao agendada para 7 dias)

Nao ha como desfazer.

AVISO

read -rp "Digite o nome do projeto para confirmar: " confirma
[ "$confirma" = "$PROJETO" ] || { echo "cancelado"; exit 1; }

echo
echo "--- desligando o agendamento primeiro"
# Enquanto ligado, o sistema continua coletando enquanto as pecas sao apagadas.
aws scheduler delete-schedule --name "$PROJETO-diario" --region "$REGIAO" 2>/dev/null \
  && echo "  agendamento removido" || echo "  (ja nao existia)"

echo
echo "--- apagando as pilhas, na ordem inversa"
for p in 06 05 04 03 02 01 00; do
  pilha="$PROJETO-$p"
  aws cloudformation describe-stacks --stack-name "$pilha" --region "$REGIAO" >/dev/null 2>&1 || {
    echo "  $pilha (ja nao existia)"; continue; }
  echo "  $pilha ..."
  aws cloudformation delete-stack --stack-name "$pilha" --region "$REGIAO"
  aws cloudformation wait stack-delete-complete --stack-name "$pilha" --region "$REGIAO" \
    && echo "     apagada" || echo "     ATENCAO: nao terminou; confira no console"
done

echo
echo "--- esvaziando e apagando os buckets que sobreviveram"
for nome in bruto audio painel trilha athena artefatos; do
  b="$PROJETO-$nome-$CONTA"
  aws s3api head-bucket --bucket "$b" 2>/dev/null || { echo "  $b (nao existe)"; continue; }
  echo "  $b ..."
  # Bucket versionado nao some com objeto dentro, nem com marcador de exclusao.
  aws s3api delete-objects --bucket "$b" --delete "$(aws s3api list-object-versions \
    --bucket "$b" --output json --query '{Objects: Versions[].{Key:Key,VersionId:VersionId}}')" \
    >/dev/null 2>&1 || true
  aws s3api delete-objects --bucket "$b" --delete "$(aws s3api list-object-versions \
    --bucket "$b" --output json --query '{Objects: DeleteMarkers[].{Key:Key,VersionId:VersionId}}')" \
    >/dev/null 2>&1 || true
  aws s3 rb "s3://$b" --force >/dev/null && echo "     apagado"
done

echo
echo "--- tabela"
aws dynamodb delete-table --table-name "$PROJETO-historico" --region "$REGIAO" >/dev/null 2>&1 \
  && echo "  apagada" || echo "  (ja nao existia)"

echo
echo "--- cofre de backup"
V="$PROJETO-cofre"
if aws backup describe-backup-vault --backup-vault-name "$V" --region "$REGIAO" >/dev/null 2>&1; then
  for arn in $(aws backup list-recovery-points-by-backup-vault --backup-vault-name "$V" \
      --region "$REGIAO" --query 'RecoveryPoints[].RecoveryPointArn' --output text); do
    aws backup delete-recovery-point --backup-vault-name "$V" --recovery-point-arn "$arn" --region "$REGIAO"
  done
  aws backup delete-backup-vault --backup-vault-name "$V" --region "$REGIAO" && echo "  apagado"
else
  echo "  (ja nao existia)"
fi

echo
echo "--- grupo de usuarios do Cognito"
POOL="$(aws cognito-idp list-user-pools --max-results 60 --region "$REGIAO" \
  --query "UserPools[?Name=='$PROJETO-usuarios'].Id" --output text)"
if [ -n "$POOL" ]; then
  aws cognito-idp delete-user-pool-domain --domain "$PROJETO-$CONTA" --user-pool-id "$POOL" \
    --region "$REGIAO" 2>/dev/null || true
  aws cognito-idp delete-user-pool --user-pool-id "$POOL" --region "$REGIAO" && echo "  apagado"
else
  echo "  (ja nao existia)"
fi

echo
echo "--- chave do KMS"
K="$(aws kms describe-key --key-id "alias/$PROJETO" --region "$REGIAO" \
  --query KeyMetadata.KeyId --output text 2>/dev/null || true)"

# Plano B: se o apelido ja tiver sumido, a chave fica orfa e so a descricao
# permite reencontra-la. Sem isso ela sobra na conta cobrando por mes.
if [ -z "$K" ]; then
  for k in $(aws kms list-keys --region "$REGIAO" --query 'Keys[].KeyId' --output text); do
    desc="$(aws kms describe-key --key-id "$k" --region "$REGIAO" \
      --query 'KeyMetadata.[Description,KeyState]' --output text 2>/dev/null || true)"
    case "$desc" in
      "Chave do projeto $PROJETO"*PendingDeletion*) : ;;
      "Chave do projeto $PROJETO"*) K="$k"; echo "  achada pela descricao (sem apelido)"; break ;;
    esac
  done
fi

if [ -n "$K" ]; then
  aws kms delete-alias --alias-name "alias/$PROJETO" --region "$REGIAO" 2>/dev/null || true
  aws kms schedule-key-deletion --key-id "$K" --pending-window-in-days 7 --region "$REGIAO" \
    --query '{chave:KeyId,apagaEm:DeletionDate}'
  echo "  exclusao agendada - ate la ela ainda aparece na conta, sem custo adicional"
else
  echo "  (ja nao existia)"
fi

echo
echo "Pronto. Confira no console se sobrou algo com o prefixo $PROJETO."
