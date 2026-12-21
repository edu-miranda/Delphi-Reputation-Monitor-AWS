# Infraestrutura como código

Os templates do CloudFormation que criam o Delphi inteiro, na região **us-east-1**.

Sete pilhas numeradas em vez de uma só. Pilha única de quarenta recursos falha
inteira quando um dá errado e leva vinte minutos para reverter; separada por
fase, você corrige uma camada por vez, e a numeração já documenta a ordem de
dependência.

---

## Pré-requisitos

- Conta AWS com cartão cadastrado
- Usuário IAM com permissão de administrador e MFA, **não** a conta raiz
- AWS CLI configurada (`aws configure`) apontando para essa conta
- Chaves de API já criadas: [SerpApi](https://serpapi.com), [GNews](https://gnews.io) e [NewsAPI](https://newsapi.org). As três têm plano gratuito e nenhuma pede cartão
- O `place_id` de cada endereço a monitorar

> **Confira a cota do Bedrock antes de começar** se for subir a camada
> generativa: Service Quotas → Amazon Bedrock → procure pelo modelo. Conta nova
> pode vir com valor aplicado **zero** em todas as cotas de inferência sob
> demanda, e aí nenhuma chamada a modelo funciona até o AWS Support liberar.

## Implantar

```bash
EMAIL=voce@exemplo.com ./implantar.sh
```

O script cria o bucket de artefatos, empacota o código das funções, sobe as sete
pilhas na ordem, e repete a pilha do painel com o domínio do CloudFront.

Para subir uma cópia de teste ao lado da principal, sem conflito de nome:

```bash
PROJETO=delphi2 EMAIL=voce@exemplo.com ./implantar.sh
```

### Ou uma pilha de cada vez

```bash
aws cloudformation package \
  --template-file 00-fundacao.yaml \
  --s3-bucket SEU-BUCKET-DE-ARTEFATOS \
  --output-template-file /tmp/00.yaml

aws cloudformation deploy \
  --template-file /tmp/00.yaml \
  --stack-name delphi-00 \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides Projeto=delphi EmailAlertas=voce@exemplo.com
```

O passo `package` é obrigatório nas pilhas que têm função Lambda: o template
aponta para uma pasta local em `codigos/lambdas/`, e é o `package` que zipa, sobe para o S3
e reescreve o template com a referência.

## Ordem e dependências

| # | Template | Cria | Importa de |
|---|---|---|---|
| 00 | `00-fundacao.yaml` | Chave do KMS, 3 buckets, tabela com PITR, segredo, trilha, vigilância, teto de gasto | nenhum |
| 01 | `01-coleta.yaml` | Papel e as duas funções de coleta | 00 |
| 02 | `02-analise.yaml` | Papel, função de análise, guardrail | 00 |
| 03 | `03-orquestracao.yaml` | Máquina de estados, agendador diário | 00, 01, 02 |
| 04 | `04-painel.yaml` | Cognito, API Gateway, função da API, CloudFront, OAC | 00 |
| 05 | `05-analitica.yaml` | Catálogo do Glue, crawler, workgroup do Athena | 00 |
| 06 | `06-operacao.yaml` | SNS, 4 alarmes, cofre e plano de backup | 00, 03, 04 |

A `delphi-dia.asl.json` é a máquina de estados, carregada pela pilha 03 com
`DefinitionSubstitutions`, ou seja, os nomes de tabela e de função entram em tempo de
implantação, não ficam escritos no arquivo.

## Por que o painel sobe duas vezes

Ovo e galinha, e não há como fugir:

```
Autorizador precisa do  →  Client ID do Cognito
Cliente do Cognito      →  precisa do endereço de retorno
Endereço de retorno     →  é o domínio do CloudFront
CloudFront              →  aponta para o API Gateway
API Gateway             →  tem o autorizador
```

A primeira passada sobe tudo com o retorno em `localhost`. A saída
**DominioPainel** dá o endereço real, e a segunda passada o grava no Cognito.
O script faz as duas sozinho.

## Parâmetros

| Parâmetro | Pilha | Para que serve | Padrão |
|---|---|---|---|
| `Projeto` | todas | Prefixo de todos os nomes | `delphi` |
| `EmailAlertas` | 00, 06 | Para onde vão orçamento e alarmes | nenhum |
| `TetoOrcamento` | 00 | Teto mensal em dólares | `5` |
| `DiasBruto` / `DiasAudio` | 00 | Expiração dos arquivos no S3 | `90` / `180` |
| `CriarGuardDuty` | 00 | `nao` se a conta já tiver o detector | `nao` |
| `CriarTrilha` | 00 | `nao` se a conta já tiver trilha | `sim` |
| `Runtime` | 01, 02, 04 | Versão do Python | `python3.12` |
| `CriarGuardrail` | 02 | Cria o guardrail do Bedrock | `sim` |
| `Horario` | 03 | Quando a coleta roda | `cron(0 22 * * ? *)` |
| `FusoHorario` | 03 | Fuso do agendador | `America/Sao_Paulo` |
| `AgendamentoAtivo` | 03 | `DISABLED` para disparar só na mão | `ENABLED` |
| `UrlPainel` | 04 | Endereço de retorno do login | `http://localhost:5500/` |
| `TetoRequisicoes` | 04 | Limite por segundo na API | `20` |
| `CriarWaf` | 04 | `sim` cria Web ACL próprio e cobrado | `nao` |
| `HorarioCatalogo` | 05 | Quando o crawler roda | semanal, segunda 3h |
| `TetoVarreduraMb` | 05 | Teto de varredura por consulta | `1024` |
| `RetencaoBackup` | 06 | Dias de retenção no cofre | `35` |

## Depois de implantar

Cinco coisas que o CloudFormation não faz, e por bons motivos:

**1 · Preencher as chaves de API.** O segredo nasce com `PREENCHER`. Credencial
nunca entra em template, porque template vai para o repositório.

```bash
aws secretsmanager put-secret-value --secret-id delphi/apis --secret-string '{
  "apikey":"SUA-CHAVE-GNEWS",
  "apikey_reserva":"SUA-CHAVE-NEWSAPI",
  "apikey_serpapi":"SUA-CHAVE-SERPAPI"
}'
```

**2 · Cadastrar as empresas.** Um item por empresa. O modelo está em
[`../docs/config-empresas.exemplo.json`](../docs/config-empresas.exemplo.json).

```bash
aws dynamodb put-item --table-name delphi-historico --item '{
  "termo":        {"S":"_config"},
  "data_aspecto": {"S":"empresa#minha-loja"},
  "empresa":      {"S":"minha-loja"},
  "nome":         {"S":"Minha Loja"},
  "tipo":         {"S":"avaliacao"},
  "busca":        {"S":"ChIJ...o place_id do endereco"}
}'
```

Para empresa monitorada por notícia, `tipo` é `noticia` e `busca` é o termo de
pesquisa. O `Choice` da máquina de estados decide o coletor por esse campo:
**adicionar empresa é inserir item, não mexer em código.**

**3 · Criar o usuário do painel.** Autocadastro está desligado de propósito.

```bash
aws cognito-idp admin-create-user \
  --user-pool-id SEU-POOL-ID \
  --username voce@exemplo.com \
  --user-attributes Name=email,Value=voce@exemplo.com Name=email_verified,Value=true
```

**4 · Confirmar a assinatura do SNS.** Chega um e-mail; clique no link. Sem
isso a assinatura fica em *Pending confirmation* e os alarmes disparam no vazio.

**5 · Subir o painel.** Ajuste o bloco `CFG` no topo de
[`../codigos/painel/index.html`](../codigos/painel/index.html) com os valores que as
saídas da pilha 04 imprimem, que são `DominioCognito` e `ClienteId`, e envie:

```bash
aws s3 cp ../codigos/painel/index.html s3://delphi-painel-SUACONTA/index.html
aws cloudfront create-invalidation --distribution-id SUA-DISTRIBUICAO --paths '/*'
```

A invalidação é necessária: sem ela o CloudFront serve a versão antiga por 24h.

## Conferir se funcionou

```bash
aws stepfunctions start-execution \
  --state-machine-arn $(aws cloudformation describe-stacks --stack-name delphi-03 \
    --query "Stacks[0].Outputs[?OutputKey=='MaquinaArn'].OutputValue" --output text) \
  --input '{}'
```

No console do Step Functions, o grafo deve abrir um ramo por empresa, cada um
descendo pelo coletor certo e terminando em `EmpresaPronta`.

## Derrubar

```bash
PROJETO=delphi2 ./derrubar.sh
```

O script desliga o agendamento, apaga as sete pilhas na ordem inversa e depois
remove os recursos marcados como **Retain**, que sobrevivem de propósito à
exclusão da pilha: os seis buckets com todas as versões, a tabela, o cofre de
backup com os pontos de recuperação, o grupo de usuários do Cognito e a chave do
KMS. Ele pede confirmação digitada e **recusa rodar contra o projeto principal**.

Se preferir à mão: ordem inversa, e **desligue o agendamento primeiro**, porque enquanto ele estiver
ligado, o sistema continua coletando e gravando enquanto você apaga as peças.

```bash
aws scheduler update-schedule --name delphi-diario --state DISABLED \
  --schedule-expression 'cron(0 22 * * ? *)' \
  --flexible-time-window Mode=OFF \
  --target "$(aws scheduler get-schedule --name delphi-diario --query Target)"

for p in 06 05 04 03 02 01; do
  aws cloudformation delete-stack --stack-name "delphi-$p"
  aws cloudformation wait stack-delete-complete --stack-name "delphi-$p"
done
```

A pilha 00 exige trabalho manual antes, porque seus recursos estão marcados como
**Retain** de propósito, para que ninguém apague dado por acidente:

| Recurso | O que fazer |
|---|---|
| Buckets | Esvaziar **inclusive as versões antigas**; bucket versionado não some com objetos dentro |
| Cofre de backup | Apagar os pontos de recuperação antes do cofre |
| Distribuição do CloudFront | `Disable`, esperar terminar, e só então `Delete` |
| Chave do KMS | Agendar exclusão; leva os 7 dias configurados |
| Tabela do DynamoDB | Apagar à mão, se quiser mesmo perder o histórico |

## Como estes templates foram escritos

O sistema foi construído clicando no console e só depois reescrito em template.
Para não reconstruir de memória, cada recurso foi extraído da conta de origem
pela CLI e comparado linha a linha. A máquina de estados saiu **idêntica**; o
resto teve divergências, em três categorias.

### Corrigido (era defeito na conta, e não escolha)

| O quê | O que acontecia |
|---|---|
| `LogoutURLs` do cliente Cognito estava **vazio** | O botão Sair do painel caía em página de erro: o Cognito recusa `logout_uri` não registrado |
| Bucket de áudio **sem política** | O comportamento `/boletim/*` aponta para ele com OAC, mas o bucket não autoriza leitura. O primeiro MP3 servido daria `AccessDenied`. Nunca apareceu porque nenhum boletim chegou a ser gerado |
| `AWSLambdaRole` anexada ao papel do Step Functions | Concede `lambda:InvokeFunction` em **todas** as funções da conta, anulando a política em linha que nomeia exatamente três. Entra por padrão quando o papel é criado pelo console |

### Melhorado (era lacuna, e o template fecha)

| O quê | Por quê |
|---|---|
| Workgroup próprio do Athena, com teto de varredura | A conta usa o `primary`, sem teto. Uma consulta mal escrita varre o bucket inteiro |
| Papel de backup nomeado | A conta usa o `AWSBackupDefaultServiceRole`, criado pelo console. Em conta nova ele não existe, e a pilha falharia |
| Nomes limpos no pool do Cognito, nos IDs de origem e num OAC só | O console gera nomes como `User pool - m1upri` e `delphi-painel.s3.us-east-1.amazonaws.com-mx3uv8kr7js` |
| Sufixo do ID da conta nos buckets | Nome de bucket é global: sem sufixo, o template não sobe em nenhuma outra conta |

### Espelhado (o valor da conta prevaleceu sobre o do rascunho)

Runtime `python3.15`; memória e tempo limite de cada função; ciclos de vida dos
buckets (365 dias no bruto, 90 no áudio, marcadores de exclusão no painel);
`PriceClass_All` no CloudFront, porque as classes reduzidas não cobrem a América
do Sul; limite de 2 req/s na API; `DEPRECATE_IN_DATABASE` no crawler; retentativa
do agendador; fuso declarado no backup.

Uma permissão que faltava no rascunho e só apareceu na política real:
**`comprehend:DetectDominantLanguage`**. O código chama o Translate com
`SourceLanguageCode='auto'`, e para detectar o idioma ele usa o Comprehend em
nome de quem chamou. Sem ela a análise falharia em toda avaliação.

## O que não está aqui

| | Por quê |
|---|---|
| **Bloqueio de SSE-C nos buckets** | Recurso novo do S3, ainda sem propriedade no CloudFormation. Os buckets originais têm `BlockedEncryptionTypes: [SSE-C]`, que impede gravação com chave fornecida pelo cliente. Para aplicar depois da implantação, em cada bucket:<br><br>`aws s3api put-bucket-encryption --bucket NOME --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"aws:kms","KMSMasterKeyID":"ARN-DA-CHAVE"},"BucketKeyEnabled":true,"BlockedEncryptionTypes":{"EncryptionType":["SSE-C"]}}]}'` |
| **Plano Free do CloudFront** | É escolha de cobrança no console, não propriedade de template. Ele inclui o WAF com até 5 regras sem mensalidade, e por isso `CriarWaf` vem em `nao` por padrão |
| **`delphi-audio`, `delphi-resumo`, Knowledge Base, chat** | A camada de IA generativa ficou de fora da v1. O código da função de áudio está em `codigos/lambdas/delphi-audio/`, implementado e testado, mas sem template porque depende do resumo, que não existe |
| **Prefixo do bucket no nome** | Os buckets levam o ID da conta no sufixo (`delphi-bruto-123456789012`) porque nome de bucket é global. O sistema original, feito pelo console, usava nomes sem sufixo |
