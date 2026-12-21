# Delphi

Monitor de reputação de empresas, feito inteiramente em serviços serverless da
AWS. Todos os dias o sistema coleta o que foi publicado sobre uma empresa, separa
elogio de reclamação por assunto, corrige a nota quando há poucas avaliações e
entrega tudo em um dashboard web autenticado.

![Painel do Delphi](docs/img/painel-visao.png)

## O problema

Acompanhar o que os clientes dizem exige alguém lendo avaliação por avaliação,
todo dia. E quando o negócio é pequeno, o número que aparece engana, porque duas
avaliações de cinco estrelas viram uma nota 5,00 que não significa nada.

O Delphi resolve os dois lados. Ele lê sozinho e diz quanta confiança aquele
número merece.

## Como funciona

1. Às 22h, o Amazon EventBridge dispara a máquina de estados.
2. Ela lê a lista de empresas direto do Amazon DynamoDB, sem nenhuma Lambda no
   meio do caminho.
3. Um Choice manda cada empresa para o coletor certo: avaliações do Google Maps
   para quem tem endereço físico, notícias para quem é grande demais para ter
   avaliação útil.
4. Um Map roda todas as empresas em paralelo, com retentativa e desvio de erro
   por empresa.
5. A análise identifica sobre qual assunto o cliente falou (preço, fila de caixa,
   prateleira vazia) e calcula a nota ajustada e o piso de satisfação.
6. O dashboard mostra o resultado, com o texto original atrás de cada número.

![Ciclo diário](docs/img/diagrama-1-ciclo.png)

E a máquina de estados mostra a mesma coisa em execução, com a decisão sendo
tomada:

![Máquina de estados](docs/img/step-functions.png)

## As três decisões que definem o projeto

A estrela dá o sentimento e a IA dá o assunto. A análise de sentimento mede
aquilo que está grudado na palavra, no contexto imediato dela. Em uma frase como
"uma loja com 22 caixas e só tendo 4 caixas abertos", o substantivo não carrega
nenhum adjetivo e a menção volta neutra, mesmo dentro de uma avaliação de uma
estrela. Foram quatro rodadas de ajuste até perceber isso e separar as duas
coisas.

Com pouca avaliação, média simples é ruído. Duas avaliações de cinco estrelas
viram 4,27 pela correção bayesiana, e os 100% de satisfação aparente viram um
piso de 34% pelo intervalo de Wilson. O dashboard mostra os dois números e
explica a diferença, em vez de exibir só um e fingir precisão.

Notícia não serve para empresa pequena. O projeto nasceu monitorando imprensa e
foi redesenhado quando ficou claro que mercado de bairro não aparece em notícia
nenhuma, e que texto de imprensa é descritivo e não opinativo. A arquitetura
passou a ter dois caminhos, escolhidos conforme o perfil da empresa.

O painel é um `index.html` único, sem framework e sem dependência, e responde
no celular:

![Painel no celular](docs/img/painel-celular.png)

## Serviços

`IAM` · `KMS` · `Secrets Manager` · `S3` · `DynamoDB` · `Lambda` ·
`Step Functions` · `EventBridge Scheduler` · `API Gateway` · `CloudFront` ·
`WAF` · `Cognito` · `Comprehend` · `Translate` · `Polly` · `Bedrock Guardrails` ·
`Glue` · `Athena` · `CloudWatch` · `X-Ray` · `CloudTrail` · `GuardDuty` ·
`SNS` · `Backup` · `Budgets`

Fontes externas: SerpApi (avaliações do Google Maps), GNews e NewsAPI (notícias,
sendo a segunda uma reserva da primeira).

## Estrutura do repositório

```
delphi/
├── codigos/
│   ├── lambdas/          as cinco funcoes, uma pasta cada
│   │   ├── delphi-coleta/              noticias (GNews, com NewsAPI de reserva)
│   │   ├── delphi-coleta-avaliacoes/   avaliacoes do Google Maps (SerpApi)
│   │   ├── delphi-analise/             Translate, Comprehend e a estatistica
│   │   ├── delphi-audio/               Polly (implementado, fora do fluxo)
│   │   └── delphi-api/                 a API que alimenta o dashboard
│   └── painel/           o dashboard, um unico index.html sem dependencia
├── iac/                  os sete templates, a maquina de estados e os scripts
└── docs/                 documentacao, diagramas, prints e exemplo de configuracao
```

Cada pasta de função tem só o arquivo `lambda_function.py`, porque nenhuma delas
usa biblioteca externa. Tudo o que o código importa (`boto3`, `json`, `os`,
`urllib`) já vem no runtime da Lambda, então não existe `requirements.txt`,
camada nem passo de build.

## Como este repositório foi feito

O sistema foi construído clicando no console da AWS. Só depois ele foi reescrito
em CloudFormation, e não de memória: cada recurso foi extraído da conta pela CLI
e comparado linha a linha com o template.

A máquina de estados saiu idêntica. O resto rendeu correções de valor, como tempo
limite, memória, ciclo de vida e limite de requisição, e também três defeitos que
estavam no ar sem ninguém ter percebido.

O primeiro é que o `LogoutURLs` do cliente Cognito estava vazio, então o botão
Sair do dashboard caía em página de erro.

O segundo é que o bucket de áudio não tinha política nenhuma, então o primeiro
boletim servido daria `AccessDenied`. Isso nunca apareceu porque nenhum boletim
chegou a ser gerado.

O terceiro é que uma política gerenciada no papel do Step Functions concedia
`lambda:InvokeFunction` em todas as funções da conta, anulando a política escrita
à mão que nomeava exatamente três.

Reescrever a infraestrutura como código não foi só empacotar o que já existia,
foi uma auditoria. O detalhamento está em
[`iac/README.md`](iac/README.md#como-estes-templates-foram-escritos).

## Implantação

A infraestrutura inteira está descrita em CloudFormation, na pasta
[`iac/`](iac/):

```bash
cd iac
EMAIL=voce@exemplo.com ./implantar.sh
```

São sete pilhas, na ordem de dependência, testadas em uma conta limpa. Elas sobem
sem erro, e o `derrubar.sh` remove tudo, inclusive os recursos marcados para
sobreviver à exclusão da pilha. O roteiro completo, os parâmetros e os cinco
passos manuais que sobram estão em [`iac/README.md`](iac/README.md).

## Custo

Cerca de US$ 2 por mês na escala de um negócio, e quase tudo é mensalidade fixa,
que é a chave do KMS, o segredo e o catálogo do Glue. A parte de IA sai por
centavos. O detalhamento está na
[documentação](docs/DOCUMENTACAO.md#11-estimativa-de-custos).

## Documentação

[`docs/DOCUMENTACAO.md`](docs/DOCUMENTACAO.md) traz a arquitetura, o fluxo de
dados, as decisões com as alternativas que foram descartadas, o que muda conforme
o porte da empresa, segurança, custos, checklist de validação, como monitorar uma
empresa nova e as armadilhas que apareceram durante a construção.

## O que não está aqui

A camada de IA generativa, que seria o resumo executivo escrito por modelo, a
Knowledge Base com RAG e o chat em linguagem natural, foi projetada mas não
entrou em operação. A conta ficou com a cota de inferência do Bedrock aplicada em
zero para todos os modelos, de todos os fornecedores, e o pedido de liberação não
foi atendido a tempo.

A arquitetura foi desenhada para que isso não parasse o resto. A coleta, a
análise, a orquestração, o dashboard, a camada analítica e o monitoramento não
dependem do Bedrock e estão funcionando. O que ficou pendente está listado em
[`docs/DOCUMENTACAO.md`](docs/DOCUMENTACAO.md#15-limites-conhecidos-e-notas-para-o-futuro).

## Licença

MIT
