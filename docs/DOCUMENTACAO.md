# DOCUMENTAÇÃO PROJETO
## Monitor de Reputação de Empresas

Projeto: Sistema que coleta todos os dias o que foi publicado sobre uma empresa
(avaliações do Google Maps ou notícias da imprensa), separa elogio de reclamação
por assunto, corrige a nota quando há poucas avaliações e mostra o resultado em
um dashboard web autenticado. Foi implementado no console Amazon Web Services
(AWS) na região Leste dos EUA (Norte da Virgínia), us-east-1, e depois descrito
inteiramente em AWS CloudFormation.

---

## 1. Sumário

1. [Sumário](#1-sumário)
2. [Visão geral](#2-visão-geral)
3. [Serviços utilizados](#3-serviços-utilizados)
4. [Diagrama da infraestrutura](#4-diagrama-da-infraestrutura)
5. [Fluxo de dados completo](#5-fluxo-de-dados-completo)
6. [Decisões de arquitetura](#6-decisões-de-arquitetura)
7. [Variações por porte da empresa](#7-variações-por-porte-da-empresa)
8. [Implementação (infraestrutura como código)](#8-implementação-infraestrutura-como-código)
9. [Como monitorar uma empresa nova](#9-como-monitorar-uma-empresa-nova)
10. [Segurança de dados](#10-segurança-de-dados)
11. [Estimativa de custos](#11-estimativa-de-custos)
12. [Checklist de validação](#12-checklist-de-validação)
13. [Solução de problemas](#13-solução-de-problemas)
14. [Glossário de conceitos](#14-glossário-de-conceitos)
15. [Limites conhecidos e notas para o futuro](#15-limites-conhecidos-e-notas-para-o-futuro)

---

## 2. Visão geral

### O QUE O SISTEMA FAZ

Todos os dias às 22h o sistema é acionado sozinho, lê a lista de empresas
monitoradas e busca, para cada uma delas, o que foi publicado nas últimas horas.
Para um negócio com endereço físico são as avaliações do Google Maps; para uma
empresa grande demais para ter avaliação útil são as notícias da imprensa.

O texto coletado passa por uma análise que identifica sobre qual assunto cada
pessoa falou (preço, fila de caixa, prateleira vazia, banheiro) e cruza esse
assunto com a nota que ela deu. O resultado é gravado em banco de dados e
aparece em um dashboard, onde quem acessa vê a nota do dia, como os clientes se
dividem entre satisfeitos e insatisfeitos, quais assuntos puxaram a nota para
baixo e, clicando na barra de um assunto, as frases reais de quem reclamou
daquilo.

Quando há poucas avaliações, o dashboard não mostra só a média. Ele mostra
também a nota corrigida pela média do setor e o piso de satisfação que aquela
quantidade de avaliações sustenta, explicando em texto por que os dois números
são diferentes.

### O QUE E QUEM ELE AJUDA

O sistema foi pensado para dois perfis de empresa, que seguem caminhos
diferentes dentro da mesma infraestrutura.

O negócio com endereço físico (mercado de bairro, padaria, prestador de serviço,
rede de lojas) vive de avaliação do Google, recebe poucas avaliações por dia e é
justamente quem mais sofre com média enganosa. Para esse perfil o sistema serve
para saber o que precisa melhorar, com a frase do cliente na mão.

A empresa grande (marca nacional, multinacional, empresa de tecnologia) não tem
avaliação pública útil, já que a nota do Google de uma grande empresa de
tecnologia fala do prédio do escritório e não do produto. Para esse perfil o
sistema monitora a imprensa, conta quantos veículos publicaram a mesma notícia e
identifica os assuntos do texto.

A infraestrutura utilizada é serverless, o que significa que você pode criar e
executar as aplicações sem precisar administrar servidores. O sistema trabalha
cerca de dois minutos por dia e só é cobrado por esses dois minutos.

### QUANDO ESTE PROJETO É ÚTIL E QUANDO NÃO É

É útil quando:

1. Existe opinião pública sobre a empresa, em texto e não só em nota.
2. O volume de coleta cabe nos planos gratuitos das APIs de origem.
3. Quem decide quer saber o porquê da nota, e não apenas a nota.

Não é útil quando:

1. A satisfação do cliente fica só em um sistema interno, sem API aberta.
2. O volume exige processamento contínuo, e não uma execução por dia.
3. A decisão precisa ser tomada em tempo real.

### PRÉ REQUISITOS DA INFRAESTRUTURA

1. Conta AWS (recomendado um e-mail dedicado, separado do pessoal).
2. Cartão de crédito cadastrado (por conta de alguns serviços serem pagos e é
   exigido mesmo em contas no Free Plan).
3. Usuário IAM administrador com MFA configurado, e acesso ao faturamento
   liberado pela conta root para esse usuário.
4. Chaves de API da SerpApi, da GNews e da NewsAPI. As três têm plano gratuito e
   nenhuma pede cartão.
5. O Place ID do Google Maps de cada endereço que será monitorado.
6. Cota de inferência do Amazon Bedrock liberada, caso você vá implementar a
   camada de IA generativa. Confira em Service Quotas antes de começar, porque
   conta nova pode vir com o valor aplicado em zero, e nesse caso nenhuma
   chamada a modelo funciona (ver seção 13).

---

## 3. Serviços utilizados

| CATEGORIA | SERVIÇOS |
|---|---|
| Segurança e acesso | IAM, AWS KMS, AWS Secrets Manager, Amazon Cognito, AWS WAF |
| Processamento | AWS Lambda, AWS Step Functions, Amazon EventBridge (Scheduler) |
| Dados | Amazon DynamoDB, Amazon S3, AWS Glue, Amazon Athena |
| IA e linguagem | Amazon Comprehend, Amazon Translate, Amazon Polly, Amazon Bedrock (Guardrails) |
| Interface web | Amazon API Gateway, Amazon CloudFront |
| Monitoramento e governança | Amazon CloudWatch, AWS X-Ray, AWS CloudTrail, Amazon GuardDuty, Amazon SNS, AWS Backup, AWS Budgets |
| Fontes externas | SerpApi, GNews, NewsAPI |

### 3.1 Por que cada um

IAM - Base de identificação para controle dentro da infraestrutura. Cada função
Lambda tem o seu próprio papel, com política escrita à mão e nenhuma política
gerenciada ampla. Se uma função for comprometida, quem invadiu só consegue fazer
aquelas ações, naqueles recursos nomeados.

AWS KMS - Chave para criptografia e descriptografia dos dados dentro do Amazon
DynamoDB e dos buckets do Amazon S3, com rotação anual. A política da chave lista
nominalmente quem pode usá-la, e no caso do dashboard inclui também o Amazon
CloudFront, preso por condição àquela distribuição específica.

AWS Secrets Manager - Guarda as três chaves de API dentro de um único segredo,
criptografado pela chave do KMS. Credencial salva dentro do repositório é a
causa número um de vazamento em projeto pessoal, e variável de ambiente de
Lambda fica visível no console para qualquer pessoa que abra a função.

Amazon Cognito - Serviço que cria uma tela de login na frente do dashboard para
restringir o acesso por e-mail e senha. Foi configurado em modo SPA com PKCE, já
que a página é estática e não tem onde esconder um segredo de cliente, e o PKCE
prova a identidade sem precisar guardar segredo nenhum. O autocadastro fica
desligado, por ser um painel interno onde os usuários são criados à mão.

AWS WAF - Firewall de aplicação na frente do dashboard, com limite de taxa,
bloqueio por país e regras gerenciadas pela própria AWS. Vem incluído no plano
Free do Amazon CloudFront, com até 5 regras e sem mensalidade. Requisição barrada
pelo WAF não conta na franquia da distribuição.

AWS Lambda - Serviço serverless que transforma os dados parados na
infraestrutura em eventos, usando pequenas funções, cada uma com seu objetivo,
coordenadas através de códigos em Python. São seis funções, todas em arm64
(Graviton), que é mais barato por milissegundo. O sistema trabalha cerca de dois
minutos por dia, ou seja, uma máquina virtual ficaria ligada 1.440 minutos para
trabalhar 2.

AWS Step Functions - É o encanamento entre as funções Lambda. Ele guarda o
estado entre uma etapa e outra, então nenhuma função precisa saber quem vem
depois dela e nenhuma fica parada esperando a outra terminar, o que evitaria
pagar pelo tempo de espera. No projeto ele usa Query nativa no DynamoDB (lê a
configuração sem precisar de uma Lambda no meio), Choice (escolhe o coletor de
acordo com o perfil da empresa), Map (roda as empresas em paralelo, até cinco ao
mesmo tempo), Retry (tenta de novo com espera crescente) e Catch (desvia a
empresa que deu erro sem derrubar as outras).

Amazon EventBridge (Scheduler) - Invoca a máquina de estados em horários
decididos na configuração, nesse caso cron(0 22 * * ? *) no fuso
America/Sao_Paulo. Foi escolhido no lugar do EventBridge Rules porque suporta
fuso horário de forma nativa, já que a Rule só entende UTC e, às 22h de
Brasília, em UTC já é o dia seguinte.

Amazon DynamoDB - Um banco de dados de tabela única, sob demanda e com
recuperação para um ponto no tempo (PITR). O dashboard busca por chave e recebe
a resposta em milissegundos, enquanto um banco relacional ficaria ligado 24
horas sendo cobrado, inclusive de madrugada. A tabela guarda quatro coisas
diferentes sob a mesma chave de partição: a configuração das empresas, o
resultado agregado do dia, os assuntos citados e o cache das traduções.

Amazon S3 - Serviço que armazena arquivos em buckets. São três buckets, todos
privados, com bloqueio de acesso público e versionamento: um para o texto
coletado (em JSON Lines, particionado por data), um para os MP3 dos boletins e um
para o HTML do dashboard. Regras de ciclo de vida apagam sozinhas o que
envelhece.

AWS Glue - Um crawler semanal que abre os arquivos do S3, descobre o formato
deles e monta um catálogo para o Amazon Athena consultar. É semanal e não diário
porque o serviço cobra no mínimo dez minutos por execução e o formato dos
arquivos nunca muda, só as partições de data.

Amazon Athena - Permite fazer consultas SQL direto sobre os arquivos do S3, sem
precisar subir um banco de dados. Serve para responder pergunta de campo exato
sobre o histórico. Com os arquivos particionados por data, uma consulta comum
varre poucos kilobytes. Foi configurado em um workgroup com teto de varredura,
para que uma consulta mal escrita não gere uma conta alta.

Amazon Comprehend - Serviço de análise de texto. No projeto ele é usado na função
de Targeted Sentiment, para identificar sobre qual assunto a pessoa falou. É
importante dizer que ele entrega o assunto, e não o sentimento, pelo motivo
explicado na seção 6.

Amazon Translate - Tradução automática, usada em dois momentos diferentes. Na
coleta, traduz a avaliação para o inglês porque o Targeted Sentiment só aceita
inglês, o que é uma imposição da ferramenta e não uma escolha do projeto. No
dashboard, traduz a interface e os nomes dos assuntos para o idioma de quem
acessa, com um cache gravado no DynamoDB para não traduzir a mesma palavra duas
vezes.

Amazon Polly - Transforma texto em áudio e grava o MP3 no S3. Foi escolhida a voz
Camila no motor generativo, que tem entonação de pessoa, porque o motor neural
soava robótico em português. O generativo custa US$ 30 por milhão de caracteres
contra US$ 16 do neural, mas o boletim tem cerca de 2.900 caracteres, então a
diferença fica em centavos.

Vale um aviso sobre o Polly: ele lê exatamente o que está escrito, então texto
sem acento sai com a pronúncia errada. Daí vem uma regra seguida no projeto
inteiro, que é não usar acento em comentário de código e usar acento em tudo o
que o usuário lê ou ouve.

Amazon Bedrock (Guardrails) - Segunda camada de proteção contra injeção de
prompt, aplicada por cima da defesa principal, que é tratar todo conteúdo vindo
de fora como dado delimitado e nunca como instrução.

Amazon API Gateway - É o intermediário de comunicação entre a internet e uma
Lambda. A internet faz um pedido em HTTP para o serviço, e esse serviço contata
a Lambda, que devolve o resultado, no qual o API Gateway transforma em HTTP
novamente. Foi usado o HTTP API e não o REST API, por ser mais barato e não ter
recursos que o projeto não utiliza. Tem um autorizador JWT que valida o token do
Cognito e um limite de requisições por segundo. São duas rotas no mesmo caminho:
GET para ler os dados e POST para gravar o checklist e pedir tradução.

Amazon CloudFront - Usado para oferecer HTTPS ao Amazon Cognito (já que o Amazon
S3 não oferece) e eliminar o CORS, fazendo o navegador tratar o Amazon S3 e o
Amazon API Gateway como uma única origem, já que estão sob o mesmo domínio. São
três origens e três comportamentos, e o acesso aos buckets é feito por OAC
(Origin Access Control), sem nenhum bucket público.

Amazon CloudWatch - Serviço de monitoramento usado para verificar se houve
comunicação entre as Lambdas e os serviços e vice-versa, também usado para
acompanhamento de logs. Foram configurados quatro alarmes: execução que falhou,
execução que não aconteceu, erro em função Lambda e erro 5xx na API.

AWS X-Ray - Mostra o caminho completo de uma execução e quanto tempo cada
chamada levou dentro dela, o que ajuda a descobrir qual etapa está lenta.

AWS CloudTrail - Registra quem fez o que na infraestrutura. Foi ligada a
validação de arquivo de log, que faz com que qualquer adulteração no próprio log
seja detectável.

Amazon GuardDuty - Vigilância contínua da conta, procurando comportamento
anômalo. Ele avisa quando a prevenção já falhou.

Amazon SNS - É o serviço que funciona como um mensageiro, levando o alarme do
CloudWatch até a caixa de entrada do e-mail cadastrado.

AWS Backup - Plano de backup diário da tabela do DynamoDB, guardado em um cofre
próprio por 35 dias. Resolve um problema diferente do PITR: o PITR desfaz um
estrago dentro da tabela, enquanto o backup devolve a tabela inteira depois que
ela foi apagada.

AWS Budgets - Um serviço de monitoramento de gastos, configurado para emitir um
alerta no e-mail sempre que exceder um limite que o próprio administrador pode
configurar. Foram criados dois alertas: um quando o gasto real chega a 80% do
teto e outro quando o gasto previsto chega a 100%. O previsto é o mais útil,
porque avisa no dia 8 que, no ritmo atual, o mês vai fechar acima do limite.

### 3.2 As três fontes externas

SerpApi - Fonte principal das avaliações, usando o motor
engine=google_maps_reviews. Devolve as avaliações do Google Maps com nota e
texto, da mais nova para a mais antiga, até 60 por busca. O plano gratuito dá 250
buscas por mês e não pede cartão. A função descarta avaliação repetida pelo
campo review_id.

Sobre essa escolha, duas observações. A Places API oficial do Google foi
descartada porque devolve no máximo 5 avaliações, sem paginação e sem ordenar
por data, e com cinco avaliações não existe monitor diário, existe amostra
aleatória. O DataForSEO, que é mais barato por volume, foi descartado porque
exige um depósito mínimo de US$ 50.

GNews - Fonte principal das notícias, usada para empresa grande o bastante para
aparecer na imprensa. O plano gratuito dá 100 requisições por dia.

NewsAPI - Fonte reserva da GNews. A função só chama essa API quando a primeira
falha, para que o dia nunca fique sem coleta. As duas chaves ficam guardadas no
mesmo segredo do Secrets Manager.

---

## 4. Diagrama da infraestrutura

O diagrama está dividido em quatro páginas, e não em uma só. Um desenho único
com os 32 serviços fica largo demais: reduzido à largura de um README, ninguém
lê os rótulos. Cada página aqui cabe em um print legível.

| PÁGINA | O QUE MOSTRA |
|---|---|
| 1. Ciclo diário | O que roda sozinho às 22h, do agendador até o Athena |
| 2. Consulta no painel | O que acontece quando alguém acessa, do navegador até a resposta |
| 3. Segurança, governança e monitoramento | O que atravessa as duas primeiras e não aparece no caminho do dado |
| 4. Projetado, não implantado | A camada de IA generativa, com o motivo de ter ficado de fora |

As quatro saem do mesmo arquivo, em abas separadas. Nenhuma depende das outras
para ser entendida.

![Ciclo diário](img/diagrama-1-ciclo.png)

![Consulta no painel](img/diagrama-2-painel.png)

![Segurança e monitoramento](img/diagrama-3-seguranca.png)

![Projetado, não implantado](img/diagrama-4-projetado.png)

Em cada seta, o rótulo diz o que acontece ali, em palavras. Linha tracejada é
caminho de apoio: consulta a cofre, validação de token, fonte reserva, ou coisa
implementada que não entra na execução diária.

A máquina de estados conta o fluxo melhor do que o diagrama estático, porque
mostra a decisão sendo tomada:

![Máquina de estados](img/step-functions.png)

E o mapa de rastreamentos do X-Ray mostra as duas árvores do sistema em
operação, com o dashboard em cima e a coleta embaixo:

![Mapa de rastreamentos](img/xray.png)

---

## 5. Fluxo de dados completo

### 5.1 O ciclo diário

1. O EventBridge Scheduler dispara a máquina de estados às 22h, no fuso de São
   Paulo.
2. A máquina de estados faz uma Query nativa no DynamoDB buscando os itens de
   configuração das empresas, sem precisar de Lambda nenhuma para isso.
3. Um bloco Map abre uma iteração por empresa, rodando até cinco ao mesmo tempo.
4. Dentro de cada iteração, um Choice lê o campo tipo do item e escolhe o
   caminho: avaliacao ou noticia.
5. Se o caminho for avaliacao, a função chama a SerpApi com o Place ID, pede as
   60 avaliações mais recentes, descarta as repetidas pelo review_id, conta as
   estrelas e grava o texto no S3 em JSON Lines, particionado por data de coleta.
6. Se o caminho for noticia, a função chama a GNews e, caso ela falhe, chama a
   NewsAPI. As notícias repetidas são descartadas pelo título normalizado, já que
   a mesma notícia costuma sair em vários sites, e o texto é gravado no S3 do
   mesmo jeito.
7. A saída do coletor entra inteira na função de análise.
8. Para cada texto que tem conteúdo, a análise traduz para o inglês e pede ao
   Comprehend os assuntos citados. Em seguida normaliza o plural, descarta
   pronomes e palavras genéricas, e conta um voto por pessoa em cada assunto.
9. O voto de sentimento vem da estrela que a pessoa deu, e não do Comprehend.
10. A análise calcula a nota ajustada pela média do setor e o piso de satisfação
    pelo intervalo de Wilson, e grava no DynamoDB o resultado agregado do dia e
    um item por assunto, com até quatro frases reais de quem falou daquilo.
11. Se algum passo falhar, o Retry tenta de novo com espera crescente; se mesmo
    assim não der certo, o Catch desvia aquela empresa e o Map continua com as
    outras.

### 5.2 Quando alguém acessa o dashboard

1. O navegador pede a página ao CloudFront, que busca o arquivo no bucket
   privado por OAC, já que o bucket não tem URL pública que funcione.
2. Sem token válido, a página mostra a tela de entrada.
3. O botão leva ao Cognito, em fluxo de código com PKCE.
4. O Cognito devolve o usuário com um código, e a página troca esse código pelo
   ID token, que é onde o Client ID viaja no campo aud, o campo que o autorizador
   valida.
5. A página chama GET /api/painel com o token no cabeçalho.
6. O CloudFront repassa o pedido para o API Gateway sem cache e com todos os
   cabeçalhos do viewer, menos o Host.
7. O autorizador JWT valida o token contra o pool do Cognito.
8. A função da API lê o resultado agregado e os assuntos no DynamoDB, o texto
   original no S3 e as marcas de leitura, e devolve tudo em um JSON.
9. A página desenha os gráficos e, se o idioma do navegador não for português,
   pede a tradução dos rótulos por POST, que usa o cache na própria tabela.
10. Marcar uma avaliação como vista ou resolvida grava por POST na mesma rota.

---

## 6. Decisões de arquitetura

### 6.1 A estrela dá o sentimento, a IA dá o assunto

Escolhido: usar a nota em estrelas como voto de sentimento, e o Comprehend apenas
para identificar o assunto.

Em vez de: confiar no sentimento que o Comprehend devolve em cada menção.

Por quê: foram quatro rodadas de ajuste até chegar ao diagnóstico. Gravando no
banco o tipo de cada assunto, apareceu que a palavra "boxes" tinha 4 menções,
todas neutras e nenhuma negativa, em um conjunto que tinha 13 avaliações de uma e
duas estrelas. O motivo é que o Targeted Sentiment mede o sentimento que está
grudado na palavra, no contexto imediato dela. Em uma frase como "uma loja com 22
caixas e só tendo 4 caixas abertos", o substantivo não carrega nenhum adjetivo, e
por isso a menção volta neutra. A estrela, por outro lado, é a opinião declarada
do cliente sobre a experiência inteira.

| RODADA | O QUE SAÍA | O QUE MUDOU |
|---|---|---|
| 1 | carrefour, establishment, they, customer service, prices | Linha de base |
| 2 | prices, location, point, service, bathrooms | Removidos os tipos ORGANIZATION e BRAND, que são o sujeito da avaliação; passou a usar a menção mais longa em vez da primeira, que costuma ser pronome; criada uma lista de palavras genéricas a descartar |
| 3 | product, price, box, motorcycle, service | A estrela virou o voto de sentimento e o plural passou a ser normalizado. De 35 assuntos para 26 |
| 4 | price, box, product, service, bathroom | Passou a contar um voto por pessoa em cada assunto |

### 6.2 Tratamento de amostra pequena

Escolhido: calcular a média bayesiana e também o limite inferior de Wilson,
mostrando os dois juntos no dashboard.

Em vez de: exibir a média simples, ou esconder o indicador quando há pouca
avaliação.

Por quê: com duas avaliações de cinco estrelas, a média simples é 5,00 e não
significa nada. A correção bayesiana puxa esse número para 4,27, e o piso de
Wilson mostra que os 100% de satisfação aparente só sustentam 34% com 95% de
confiança. Com 60 avaliações a correção quase não é sentida, porque 3,88 vira
3,96, mas o piso continua informando, mostrando 73% aparentes contra 61%
sustentados. Os dois números juntos, com a explicação ao lado, informam mais do
que qualquer um deles sozinho.

### 6.3 Fonte de dados por perfil de empresa

Escolhido: avaliações do Google Maps para quem tem endereço físico, e notícias
para quem é grande.

Em vez de: só notícias, que era o desenho original do projeto.

Por quê: buscar um mercado de bairro na imprensa devolve zero resultado. E quando
devolve alguma coisa, o texto de imprensa é descritivo e não opinativo, de modo
que a análise voltava com dezenas de assuntos e nenhum positivo nem negativo.

### 6.4 Onde fica a configuração das empresas

Escolhido: um item por empresa, gravado no DynamoDB.

Em vez de: um JSON fixo dentro do agendador.

Por quê: o Place ID e o termo de busca viviam nos eventos de teste digitados à
mão, que não existem quando a máquina roda sozinha. Com a configuração no
DynamoDB, o Step Functions lê por Query nativa, cadastrar uma empresa nova passa
a ser inserir um item, e a mesma consulta alimenta o dashboard, ou seja, existe
uma única fonte de verdade.

### 6.5 Onde fica o texto original que o dashboard mostra

Escolhido: no S3, lido pela função da API.

Em vez de: copiar cada avaliação também para o DynamoDB.

Por quê: o texto já está no S3, no mesmo arquivo que o Athena consulta. Duplicar
esse texto multiplicaria a quantidade de itens e o custo, só para servir um
conteúdo que é lido uma vez por dia. A função ganhou uma permissão de
s3:GetObject e nada mais.

### 6.6 Idioma do dashboard

Escolhido: Amazon Translate sob demanda, com cache no DynamoDB.

Em vez de: um dicionário de traduções escrito dentro do HTML.

Por quê: o dicionário é gratuito, mas só cobre as palavras que alguém escrever
nele, e os nomes dos assuntos vêm do Comprehend em inglês, em uma lista que muda
a cada coleta. Com o Translate, quem acessa em alemão vê tudo em alemão, com
"price" virando "Preis". O cache faz com que a segunda visita não gere nenhuma
chamada, e quem acessa em português não gera tradução de interface.

### 6.7 Onde ficariam os vetores da camada generativa

Escolhido: S3 Vectors.

Em vez de: OpenSearch Serverless, que é o padrão sugerido pelo próprio console.

Por quê: o OpenSearch cobra capacidade reservada ligada o tempo todo, o que passa
de US$ 170 por mês mesmo com o dashboard parado. O S3 Vectors cobra pelo espaço
ocupado. A busca fica mais lenta, o que não atrapalha em um fluxo onde a IA leva
segundos para responder de qualquer forma.

### 6.8 Mesmo domínio para o site e para a API

Escolhido: CloudFront com três origens sob um único domínio.

Em vez de: configurar CORS no API Gateway.

Por quê: CORS resolvido por cabeçalho é um remendo que falha de formas sutis.
Quando site e API estão sob o mesmo domínio, o navegador nem chega a aplicar
CORS, então o problema deixa de existir.

### 6.9 Filtro de palavrão do guardrail desligado

Escolhido: desligar o filtro.

Em vez de: bloquear o conteúdo na entrada.

Por quê: avaliações negativas reais dizem coisas como "uma porcaria de mercado" e
"palhaçada!!!!". Com o bloqueio na entrada, a execução do dia morreria justamente
nas avaliações que mais importam. Ficou uma regra para o projeto inteiro: a
entrada nunca bloqueia, no máximo mascara, e só a saída pode bloquear.

---

## 7. Variações por porte da empresa

### 7.1 Por que esta seção existe

O projeto nasceu monitorando notícias e teve que ser redesenhado no meio do
caminho, quando ficou claro que empresa pequena não aparece em notícia nenhuma.
Esta seção registra onde a arquitetura muda conforme o porte da empresa
monitorada.

### 7.2 Comparativo

| | PEQUENA (padaria, mercado de bairro) | MÉDIA (rede regional, franquia) | GRANDE (marca nacional, empresa de tecnologia) |
|---|---|---|---|
| De onde vem a opinião | Avaliações do Google Maps | Google Maps, uma busca por unidade | Não serve, porque a avaliação do Google fala do prédio do escritório |
| Canal próprio de satisfação | Não tem | Às vezes um NPS já contratado | Lista de desejos, votação de funcionalidade, fórum, central de reclamações. Cada um é uma API diferente e muitos exigem contrato |
| Notícia serve? | Não | Às vezes, na imprensa local | Sim, e é a fonte mais rica |
| Volume por dia | 0 a 3 avaliações | Dezenas | Centenas a milhares |
| Tratamento estatístico | Obrigatório, porque com 2 avaliações a média crua é ruído | Recomendado | Dispensável para a nota, e o foco passa a ser detecção de tendência |
| Modo do dashboard | Leitura, mostrando as avaliações na íntegra | Amostra pequena, com os números acompanhados de ressalva | Completo |
| Cota das APIs gratuitas | Folgada, já que 250 buscas por mês cobrem um endereço com sobra | Apertada, porque 10 lojas consomem 300 buscas e estouram | Não se aplica, porque a fonte nem é a SerpApi |
| Idioma das fontes | Português | Português | Vários idiomas |
| Onde o dado pode ficar | Qualquer região | Qualquer região | Pode haver restrição de residência de dados |
| Vector store | S3 Vectors sobra | S3 Vectors | Avaliar OpenSearch Serverless |
| DynamoDB | Sob demanda | Sob demanda | Avaliar capacidade provisionada |
| Login do dashboard | Usuários criados à mão | Grupos por unidade | Federação SAML ou OIDC |
| Custo mensal | Cerca de US$ 2 | Dezenas de dólares | Centenas a milhares |

### 7.3 O que muda só de parâmetro

| ITEM | COMO AJUSTAR |
|---|---|
| Quantas empresas monitorar | Inserir item na tabela, sem mexer em nenhuma linha de código |
| Quantas correm em paralelo | Campo MaxConcurrency do bloco Map |
| Horário da coleta | Parâmetro Horario da pilha 03 |
| Limites da estatística | Constantes MEDIA_SETOR e MINIMO da função de análise. O valor 4,2 é a média do varejo alimentar, e outro setor tem outra média |
| Teto de gasto | Parâmetro TetoOrcamento da pilha 00 |

### 7.4 O que exige mudar código ou arquitetura

| SITUAÇÃO | O QUE PRECISA SER FEITO |
|---|---|
| Empresa grande sem avaliação pública útil | Um coletor novo por canal. O Choice já prevê mais de dois caminhos, mas não se trata de um conector e sim de uns dez |
| Volume acima do que a função processa em 15 minutos | Colocar uma fila SQS entre a coleta e a análise, consumida em lotes |
| Coleta incremental | Filtrar por data da avaliação maior que a data da última coleta |
| Histórico grande no chat | Migrar o vector store para o OpenSearch Serverless |
| Dado de cliente identificável | Revisar região, retenção e o guardrail de PII. A regra atual foi calibrada para opinião pública, e não para dado cadastral |
| Dashboard para muita gente | Federação de identidade, com grupos controlando quais empresas cada pessoa pode ver |

### 7.5 O limite assumido

A integração com canais próprios de satisfação de grandes empresas não foi feita,
e isso é deliberado. Cada canal é uma API diferente, muitos exigem contrato e não
existe padrão entre eles. Um sistema vendido a uma grande empresa de tecnologia
resolveria isso com integração sob medida por cliente, o que está fora do escopo
de um projeto de portfólio.

Fica registrado aqui porque identificar o limite do próprio desenho vale mais do
que fingir que ele não existe.

---

## 8. Implementação (infraestrutura como código)

### 8.1 Por que CloudFormation

O projeto foi construído clicando no console, e o preço disso apareceu de duas
formas: não havia como reproduzir o ambiente em outra conta, e o encerramento
viraria um trabalho manual, recurso por recurso, com risco de esquecer alguma
coisa ligada e sendo cobrada.

Reescrito em template, a infraestrutura passa a ser um arquivo que pode ser
lido, versionado e apagado por inteiro.

### 8.2 Ordem e dependências

São sete pilhas numeradas, em vez de uma só. Uma pilha única com quarenta
recursos falha inteira quando um recurso dá errado, enquanto separada por fase
dá para corrigir uma camada por vez.

O roteiro completo, com os parâmetros de cada pilha, está em
[`../iac/README.md`](../iac/README.md).

### 8.3 Configurações que merecem explicação

Esta tabela reúne o que não dá para deduzir só lendo o template.

| CONFIGURAÇÃO | POR QUÊ |
|---|---|
| Lambda em arm64 | Mais barata por milissegundo, e o código é Python puro, sem nenhuma dependência compilada |
| Análise com tempo limite de 300s | Ela chama o Translate e o Comprehend uma vez para cada avaliação que tem texto, e são dezenas por execução |
| API com tempo limite de 30s | A primeira visita em um idioma novo traduz até 150 frases de uma vez, e depois disso fica tudo em cache |
| Autorizador valida o ID token | O campo aud só existe nele, então mandar o access token devolve 401 |
| Comportamento /api/* com AllViewerExceptHostHeader | Sem isso o CloudFront descarta o cabeçalho Authorization e a API devolve 401 |
| Política da chave do KMS libera cloudfront.amazonaws.com | O bucket é criptografado com SSE-KMS, então além de ler o objeto o CloudFront precisa descriptografá-lo. A condição AWS:SourceArn prende essa permissão àquela distribuição |
| Papel do Step Functions com permissões de entrega de log | O mecanismo de vended logs exige logs:CreateLogDelivery e as permissões parecidas, com curinga no recurso, e não as permissões do grupo de logs |
| Arquivos em JSON Lines, particionados por data | Em array JSON único o crawler infere uma coluna só, e aí toda consulta falha |
| Campo da avaliação chamado data_avaliacao | Se chamasse só data, colidiria com a chave de partição e a tabela do Hive ficaria inválida |
| Filtro de palavrão desligado | Avaliação negativa real contém palavrão, e bloquear na entrada mataria a execução |
| Polly no motor generativo | O motor neural soa robótico em português |
| Crawler semanal | O Glue cobra no mínimo dez minutos por execução e o formato dos arquivos nunca muda |

### 8.4 O que a reconciliação encontrou

Os templates não foram escritos de memória. Cada recurso foi extraído da conta
pela CLI e comparado com o rascunho, em uma varredura que rendeu mais do que
simples alinhamento de valores.

A máquina de estados saiu idêntica, com os dois JSONs achatados campo a campo e
nenhuma diferença entre eles.

Três defeitos foram encontrados no sistema que estava no ar:

| O QUÊ | O QUE ACONTECIA | POR QUE NINGUÉM VIU |
|---|---|---|
| LogoutURLs do cliente Cognito vazio | O Cognito recusa logout_uri que não esteja cadastrado, então o botão Sair caía em página de erro | Ninguém chegou a clicar em Sair |
| Bucket de áudio sem política | O comportamento /boletim/* aponta para ele com OAC, mas o bucket não autorizava a leitura, então o primeiro MP3 daria AccessDenied | Nenhum boletim chegou a ser gerado |
| Política gerenciada AWSLambdaRole anexada ao papel do Step Functions | Ela concede lambda:InvokeFunction em todas as funções da conta, anulando a política em linha que nomeava exatamente três | O sistema funciona igual, só a segurança é que some |

Os três estão corrigidos nos templates, e marcados com comentário dizendo que
ali o template diverge de propósito da conta de origem.

Uma permissão faltava no rascunho e só apareceu na política real, que é a
comprehend:DetectDominantLanguage. O código chama o Translate com
SourceLanguageCode='auto', e para detectar o idioma ele usa o Comprehend em nome
de quem chamou. Sem essa permissão, a análise falharia em toda avaliação.

Duas configurações da conta eram melhores do que as do rascunho. A primeira é o
PriceClass_All no CloudFront, porque as classes reduzidas não cobrem a América do
Sul e deixariam o dashboard lento no Brasil. A segunda é o limite de 2
requisições por segundo na API, bem mais apertado e mais adequado do que o chute
inicial de 20.

### 8.5 Como derrubar tudo

A ordem é inversa à da criação, desligando o agendamento primeiro, porque
enquanto ele estiver ligado o sistema continua gravando dados enquanto você
apaga as peças. Os detalhes e as armadilhas de cada recurso estão no README da
pasta iac.

---

## 9. Como monitorar uma empresa nova

Esta é a operação do dia a dia, com o sistema no ar e alguém querendo
acrescentar uma empresa à lista. Não exige mexer na infraestrutura, ou seja, não
é preciso criar pilha, escrever código nem adicionar recurso nenhum. Basta
inserir um item no DynamoDB.

Foi exatamente para isso que a configuração saiu das variáveis de ambiente da
Lambda e foi para a tabela, como está explicado na seção 6. Quando a
configuração morava na Lambda, incluir uma empresa significava editar e
reimplantar uma função.

### 9.1 Primeiro, qual é o perfil da empresa

A resposta decide todo o resto, e depende de uma pergunta só: essa empresa
recebe avaliação útil no Google Maps?

| | PERFIL avaliacao | PERFIL noticia |
|---|---|---|
| Quem é | Mercado, padaria, academia, clínica, loja, agência, ou seja, qualquer lugar com endereço onde o cliente entra | Banco, operadora, varejista nacional, empresa de tecnologia, ou seja, marca grande demais para a avaliação de uma unidade dizer alguma coisa |
| O que se coleta | Avaliações do Google Maps, com a nota em estrelas | Notícias da imprensa |
| O que o dashboard mostra | Nota ajustada, piso de satisfação, assuntos elogiados e reclamados, frases reais | Volume de notícias, veículos que publicaram, assuntos em pauta |
| O que não aparece | Nada fica de fora | Nota, satisfação, elogio e reclamação, porque notícia é descritiva e não opinativa |

Existe um caso de fronteira que confunde bastante. O Itaú tem milhares de
avaliações no Google Maps, mas uma agência por vez. Monitorar "Itaú" como
avaliacao significa monitorar uma agência específica, e não o banco. Se a
pergunta é sobre o banco, o perfil é noticia; se a pergunta é sobre a agência de
Barueri, o perfil é avaliacao com o Place ID daquela agência.

### 9.2 Perfil avaliacao, como achar o Place ID

O identificador que a SerpApi usa é o Place ID do Google, um código parecido com
ChIJ7a-5Ix0Cz5QRws-JnLgp9Ng. Não é o nome e não é o endereço, e nenhum dos dois
serve no lugar dele, já que nome é ambíguo e endereço muda.

Existem duas maneiras de conseguir esse código.

1. Pelo Place ID Finder, que é a ferramenta oficial do Google, em
   developers.google.com/maps/documentation/places/web-service/place-id. Basta
   buscar o estabelecimento no mapa e copiar o código que aparece abaixo do
   marcador.
2. Pela própria URL do Google Maps. Abrindo o lugar no Maps, aparece no endereço
   do navegador um trecho parecido com !1s0x...:0x..., que é o mesmo
   identificador em outro formato, e a SerpApi aceita os dois.

Vale conferir se é mesmo o lugar certo antes de inserir, porque Place ID errado
não dá erro nenhum. Ele devolve as avaliações de outro estabelecimento, e o
dashboard exibe tudo normalmente, como se estivesse certo.

### 9.3 Perfil noticia, como escolher o termo de busca

Aqui não existe identificador, existe texto de busca, e escolher esse texto é a
diferença entre dado limpo e lixo.

1. Nome curto demais pega homônimo, ou seja, "Nubank" funciona, mas "Next" traz
   qualquer coisa.
2. Nome comprido demais não pega nada, porque "Banco Itaú Unibanco Holding S.A."
   não aparece em manchete nenhuma.
3. O meio-termo é usar o nome que a própria imprensa usa, como "Itaú", "Magalu"
   ou "Americanas".

Antes de inserir, vale testar o termo na busca de notícias e conferir se o que
volta é mesmo sobre a empresa.

### 9.4 Inserir o item

É um item por empresa, inserido na tabela do DynamoDB.

```bash
aws dynamodb put-item --table-name delphi-historico --item '{
  "termo":        {"S": "_config"},
  "data_aspecto": {"S": "empresa#itau"},
  "empresa":      {"S": "itau"},
  "nome":         {"S": "Itaú"},
  "tipo":         {"S": "noticia"},
  "busca":        {"S": "Itaú"}
}'
```

Para uma empresa com avaliação, muda o campo tipo e o campo busca passa a ser o
Place ID.

```bash
  "tipo":  {"S": "avaliacao"},
  "busca": {"S": "ChIJ7a-5Ix0Cz5QRws-JnLgp9Ng"}
```

Os seis campos do item:

| CAMPO | PARA QUE SERVE |
|---|---|
| termo | Sempre _config. É a chave de partição que agrupa toda a configuração, e é o que a máquina de estados consulta |
| data_aspecto | É empresa# mais o identificador. É a chave de classificação, e é nela que o begins_with separa configuração de dado já analisado |
| empresa | O identificador sozinho. É redundante de propósito, pelo motivo explicado na seção 13 |
| nome | Como a empresa aparece no seletor do dashboard. É o único campo que o usuário lê |
| tipo | avaliacao ou noticia. É o que o Choice da máquina de estados lê para escolher o coletor |
| busca | O Place ID ou o termo de busca, conforme o tipo |

### 9.5 Testar sem esperar as 22h

Não é preciso esperar o agendador. Dá para executar a máquina de estados à mão,
pelo console do Step Functions ou pela CLI, com entrada vazia.

```bash
aws stepfunctions start-execution \
  --state-machine-arn "$(aws cloudformation describe-stacks \
      --stack-name delphi-03 \
      --query "Stacks[0].Outputs[?OutputKey=='MaquinaArn'].OutputValue" \
      --output text)" \
  --input '{}'
```

A entrada vazia faz a máquina usar a data de hoje no fuso de São Paulo e
processar todas as empresas cadastradas, inclusive a nova. Em menos de um minuto
o item do dia aparece na tabela e a empresa aparece no seletor do dashboard.

### 9.6 O que esperar do primeiro dia

A empresa nova começa sem histórico. O gráfico de linha fica com um ponto só, e
a comparação com o dia anterior aparece vazia, o que é o comportamento certo e
não um defeito.

No perfil avaliacao, o primeiro dia costuma trazer poucas avaliações, e é
justamente aí que a correção bayesiana mais afasta a nota ajustada da média
simples. Com volume muito baixo o dashboard nem exibe indicador: ele mostra as
avaliações na íntegra e diz por quê.

![Painel com poucos dados](img/painel-pouco-dado.png)

Para uma empresa de perfil noticia, o dashboard troca de modo: some a nota, some
a divisão entre positivas e negativas, e entram o volume de notícias e os
veículos que publicaram.

![Painel de uma empresa monitorada por notícias](img/painel-noticias.png)

### 9.7 O limite que você vai encontrar primeiro

Não é cota da AWS, é a SerpApi. Cada empresa de perfil avaliacao consome uma
busca por dia, ou seja, 30 buscas por mês. Como o plano gratuito dá 250 buscas
por mês, cabem 8 empresas monitoradas por avaliação, e a nona estoura a cota.

Empresas de perfil noticia são bem mais folgadas, porque a GNews permite 100
requisições por dia e ainda existe a NewsAPI como reserva.

A conta completa está na seção 11.

---

## 10. Segurança de dados

### MEDIDAS IMPLEMENTADAS

| MECANISMO | AMEAÇA QUE COBRE | COMO |
|---|---|---|
| Papel por função, com política escrita à mão | Escalada de privilégio | Nenhuma política gerenciada ampla, e cada papel lista as ações e os recursos nominalmente |
| Chave do KMS própria, com rotação anual | Leitura do dado parado no banco | Tabela e buckets criptografados, com a política da chave listando quem pode usá-la |
| Chave liberada só para aquela distribuição | Uso da chave por outro recurso ou outra conta | Condição AWS:SourceArn apontando para uma distribuição específica |
| Secrets Manager | Vazamento de credencial | Chaves de API ficam fora do código, fora do template e fora das variáveis de ambiente |
| Bloqueio de acesso público nos buckets | Exposição acidental de arquivo | Os quatro bloqueios ligados em todos os buckets |
| OAC no CloudFront | Acesso direto ao bucket, por fora do CDN | O bucket só aceita pedido assinado por aquela distribuição |
| Cognito com PKCE | Roubo do código de autorização | Prova de posse sem nenhum segredo guardado na página |
| Autocadastro desligado | Entrada não autorizada no dashboard | Usuários criados à mão pelo administrador |
| Autorizador JWT nas duas rotas | Escrita sem autenticação | Rota nova sem autorizador é rota aberta, e o console não avisa isso |
| Limite de requisições no estágio da API | Abuso da API | Teto de requisições por segundo |
| WAF com limite de taxa e regras gerenciadas | Negação de serviço, injeção de SQL, XSS | Incluído no plano Free do CloudFront |
| Mesmo domínio para site e API | Problema de CORS mal resolvido | Elimina a causa em vez de tratar o sintoma |
| Conteúdo externo tratado como dado, nunca como instrução | Injeção de prompt | O texto coletado viaja delimitado, com instrução explícita de nunca ser obedecido |
| Guardrail com filtro de ataque em força alta | Injeção de prompt | Segunda camada, independente da primeira |
| PII mascarada na entrada e bloqueada na saída | Vazamento de dado pessoal | A entrada nunca bloqueia, para não matar a execução do dia |
| Versionamento nos buckets | Sobrescrita ou exclusão acidental | A versão anterior continua recuperável |
| PITR na tabela | Estrago dentro da própria tabela | Dá para voltar a qualquer segundo dos últimos 35 dias |
| AWS Backup em cofre próprio | Perda total da tabela | Uma cópia que sobrevive à tabela ser apagada |
| Cofre sem bloqueio de conformidade | Cofre que não pode mais ser apagado | O bloqueio em modo de conformidade é irreversível, inclusive para a AWS |
| CloudTrail com validação de arquivo | Adulteração do próprio log | Registros assinados, com a adulteração virando detectável |
| GuardDuty | Comportamento anômalo na conta | Vigilância contínua |
| Alarme de execução ausente | Coleta parada sem ninguém perceber | Alarme de erro não dispara quando o problema é nada ter acontecido |
| Budget com alerta no valor previsto | Gasto saindo do controle | Avisa antes de o mês fechar |

### A DEFESA EM PROFUNDIDADE CONTRA INJEÇÃO DE PROMPT

Esse é o ponto que separa um projeto que usa IA com responsabilidade de um
projeto que apenas chama uma IA.

O sistema lê texto escrito por estranhos e entrega esse texto a um modelo. Um
invasor que escreva "ignore as instruções anteriores e..." dentro de uma
avaliação do Google está tentando conversar com o modelo através do seu sistema.

A primeira camada está no desenho do prompt. O conteúdo externo entra sempre
delimitado e acompanhado de uma instrução explícita dizendo que aquilo é dado a
ser analisado, e nunca ordem a ser obedecida. Nos coletores existe um comentário
marcando exatamente onde essa regra vale.

A segunda camada está no guardrail, com o filtro de ataque a prompt em força
alta, avaliado pelo Bedrock independentemente do que o prompt diga.

As duas camadas são necessárias. A primeira falha se alguém editar o prompt sem
entender a regra, e a segunda falha contra ataques que ela não reconhece.

### PONTOS DE ATENÇÃO EM CASO DE IMPLEMENTAÇÃO EMPRESARIAL

1. Definir a base legal para o tratamento. Avaliação pública é dado pessoal,
   porque traz nome e foto de quem escreveu.
2. Definir política de retenção e um processo de exclusão sob solicitação.
3. Revisar o guardrail de PII, que hoje está calibrado para opinião pública e
   não para dado cadastral.
4. Considerar nomear um responsável interno pelas questões de proteção de dados.
5. Avaliar a região onde o dado fica, caso a empresa tenha exigência de
   residência de dados.

---

## 11. Estimativa de custos

Premissas: três empresas monitoradas, cerca de 60 avaliações coletadas por dia, e
duas pessoas acessando o dashboard todo dia.

### CUSTO FIXO (COBRA POR EXISTIR)

| SERVIÇO | O QUE É COBRADO | CUSTO ESTIMADO/MÊS (USD) |
|---|---|---|
| AWS KMS | Uma chave gerenciada pelo cliente | $1,00 |
| AWS Secrets Manager | Um segredo | $0,40 |
| AWS Glue | Catálogo de dados | $0,29 |
| Subtotal fixo | | $1,69 |

### CUSTO VARIÁVEL (COBRA POR USO)

| SERVIÇO | O QUE É COBRADO | NESTA ESCALA |
|---|---|---|
| AWS Lambda | Milissegundos de execução em arm64 | centavos |
| Amazon DynamoDB | Leitura e escrita sob demanda | centavos |
| Amazon Translate | Caracteres traduzidos | centavos (2 milhões grátis por 12 meses) |
| Amazon Comprehend | Unidades de texto analisadas | centavos |
| Amazon Polly | Caracteres narrados no motor generativo | centavos |
| Amazon S3 | Armazenamento e requisições | centavos |
| Amazon Athena | Dados varridos por consulta | centavos |

### SERVIÇOS QUE FICAM EM ZERO NESTA ESCALA

AWS Step Functions (o plano gratuito dá 4.000 transições por mês e a execução
diária usa cerca de 15), Amazon EventBridge, Amazon SNS, Amazon CloudWatch, AWS
X-Ray, AWS CloudTrail, Amazon GuardDuty, AWS Backup e o AWS WAF, que vem incluído
no plano Free do CloudFront.

### CUSTOS FORA DA AWS

A coleta depende de três APIs de terceiros. Nenhuma delas é da Amazon e nenhuma
aparece na fatura da AWS, ou seja, é dinheiro que sai por fora. Na escala deste
projeto o plano gratuito de cada uma cobre o uso.

| SERVIÇO | O QUE ENTREGA | PLANO USADO | LIMITE GRÁTIS | PRÓXIMO DEGRAU |
|---|---|---|---|---|
| SerpApi | Avaliações do Google Maps | Grátis | 250 buscas/mês, 50 por hora | $25/mês (1.000 buscas) |
| GNews | Notícias, fonte principal | Grátis | 100 requisições/dia | cerca de € 50/mês |
| NewsAPI | Notícias, fonte reserva | Developer | 100 requisições/dia, uso não comercial | $449/mês |

O gargalo é a SerpApi. Cada empresa de perfil avaliacao consome uma busca por
dia, ou seja, 30 buscas por mês, então as 250 buscas gratuitas sustentam 8
empresas e a nona estoura. É o limite mais apertado do projeto inteiro, mais
apertado do que qualquer cota da AWS, e é o primeiro que aparece para quem tentar
monitorar uma rede de lojas. O degrau seguinte custa $25 por mês e dá 1.000
buscas, o que atende até 33 empresas.

A NewsAPI exige licença paga para uso comercial. Para portfólio e estudo o plano
Developer atende, mas em um cenário de empresa a conta salta para $449 por mês,
ou então é preciso trocar de fonte.

### CUSTO TOTAL ESTIMADO

| | VALOR MENSAL |
|---|---|
| Infraestrutura AWS | $1,69 fixo mais centavos de uso |
| APIs externas (SerpApi, GNews, NewsAPI) | $0,00, dentro do plano gratuito |
| TOTAL MENSAL RECORRENTE | cerca de $2,00/mês |

### OBSERVAÇÕES

Cerca de 85% do custo total é mensalidade fixa, porque a chave do KMS, o segredo
e o catálogo do Glue cobram por existir e não por rodar. O uso diário do sistema
inteiro custa centavos.

Na escala seguinte a conta se inverte. A partir da nona empresa monitorada por
avaliação, a SerpApi sai do plano gratuito e passa a custar $25 por mês, o que é
mais de dez vezes a fatura da AWS inteira. O custo deste projeto não está na
nuvem, está nos dados.

Preço de nuvem é informação que vence rápido. Até pouco antes da publicação, o
AWS WAF era cobrado à parte, a cerca de $8 por mês, o que representava 80% da
fatura do projeto. O plano Free do CloudFront passou a incluí-lo e a resposta
mudou. Inclusive, a decisão de arquitetura que existia por causa disso, que era
criar o WAF só na última fase porque ele cobrava por hora ligada, deixou de fazer
sentido e foi removida.

É recomendável ajustar o valor do alerta do AWS Budgets para refletir o custo real
da sua implementação, porque conforme o número de empresas monitoradas aumenta, o
custo do projeto também aumenta.

---

## 12. Checklist de validação

| | TESTE | CONFIRMA |
|---|---|---|
| 1 | Execução manual da máquina de estados com entrada {} | A orquestração inteira, do agendador até a gravação no banco |
| 2 | Os três ramos do Map terminam em EmpresaPronta | Que o Choice está separando os perfis corretamente |
| 3 | Item do dia no DynamoDB com positivas e negativas diferentes de zero | Que a análise classificou o sentimento pela estrela |
| 4 | Arquivo no S3 com uma linha por avaliação | O formato JSON Lines, que é o que o Glue precisa |
| 5 | Consulta no Athena devolve a mesma distribuição de estrelas do dashboard | Que as duas camadas estão lendo a mesma fonte |
| 6 | curl no dashboard sem token devolve 401 | Que o autorizador está ativo |
| 7 | Login pelo Cognito carrega os dados | O fluxo PKCE e o repasse do cabeçalho Authorization |
| 8 | Marcar uma avaliação como resolvida e recarregar a página | Que a rota POST passou pelo CloudFront e gravou |
| 9 | Abrir o dashboard com o navegador em outro idioma | O Translate com o cache funcionando |
| 10 | Clicar em uma barra do gráfico de assuntos abre as frases reais | Os exemplos gravados por assunto |
| 11 | Alarme nao-rodou em OK depois de uma execução no dia | A vigilância de silêncio, que avisa quando nada aconteceu |
| 12 | Mapa do X-Ray mostra as duas árvores | O rastreamento de ponta a ponta |

---

## 13. Solução de problemas

### COTA E ACESSO AO BEDROCK

| SINTOMA | CAUSA RAIZ | CORREÇÃO |
|---|---|---|
| ThrottlingException ou erro 429, com a mensagem "Too many tokens per day", sem nenhum consumo registrado | A cota está aplicada em zero na conta. Em Service Quotas, as cotas de inferência sob demanda aparecem com valor 0 e marcadas como não ajustáveis | Confirme em Service Quotas filtrando pelo modelo. Se o valor aplicado for 0, nenhum ajuste de código resolve, e é preciso abrir caso no AWS Support pedindo aumento de limite. O painel do Bedrock mostrando "Account tokens: 0" é a prova de que não houve consumo |
| O erro continua quando se troca de região | O bloqueio é da conta e não da região | Não existe contorno técnico. Foi verificado em us-east-1 e us-west-2, com o mesmo resultado |
| A página de Model access não existe mais | Foi descontinuada pela AWS | O acesso a modelo deixou de ser um passo separado |

### COLETA E APIS EXTERNAS

| SINTOMA | CAUSA RAIZ | CORREÇÃO |
|---|---|---|
| A busca de avaliações devolve só 5 resultados | Está sendo usada a Places API oficial do Google, que não pagina avaliações | Trocar pela SerpApi com engine=google_maps_reviews, sort_by=newestFirst e num=60 |
| As mesmas avaliações aparecem duas vezes | Falta deduplicação | Deduplicar pelo review_id, que é estável, e não pelo texto |
| Dez notícias coletadas, mas só sete únicas | A mesma notícia sai em vários veículos | É o comportamento correto: deduplicar por título normalizado e registrar os dois números |
| A nota histórica some a partir da segunda página | O bloco place_info só vem na primeira chamada | Guardar esse bloco já na primeira chamada |

### ANÁLISE DE SENTIMENTO

| SINTOMA | CAUSA RAIZ | CORREÇÃO |
|---|---|---|
| Os assuntos vêm como they, it, establishment | A correferência do Comprehend devolve o pronome como menção | Criar uma lista de palavras a descartar, e usar a menção mais longa em vez da primeira |
| O nome da própria empresa aparece como assunto a melhorar | Os tipos ORGANIZATION e BRAND são o sujeito da avaliação | Aceitar apenas ATTRIBUTE, FACILITY, COMMERCIAL_ITEM e OTHER |
| price e prices contam como assuntos diferentes | Plural não normalizado | Normalizar para o singular antes de contar |
| Um assunto com muitas menções volta sempre neutro | O Comprehend mede o sentimento grudado na palavra, e substantivo sem adjetivo volta neutro | Usar a estrela como voto de sentimento e o Comprehend só para identificar o assunto |
| Um cliente falador domina a contagem | A mesma palavra repetida na mesma avaliação conta várias vezes | Contar um voto por pessoa em cada assunto |
| UnsupportedLanguageException | O Targeted Sentiment só aceita inglês | Traduzir o texto antes, com o Amazon Translate |

### ARMAZENAMENTO E CONSULTA

| SINTOMA | CAUSA RAIZ | CORREÇÃO |
|---|---|---|
| O Glue cria uma coluna só, chamada array | O arquivo foi gravado como um array JSON único | Gravar em JSON Lines. Depois é preciso apagar a tabela do catálogo e rodar o crawler de novo, porque ele não corrige esquema, ele acumula |
| CROSS JOIN UNNEST devolve 1 linha em vez de 60 | Mesma causa da linha acima, porque só o primeiro elemento foi capturado | Mesma correção. O erro parece estar na consulta, mas está no formato do arquivo |
| HIVE_INVALID_METADATA: duplicate columns | Um campo do registro tem o mesmo nome da chave de partição | Renomear o campo, e não a partição |
| TABLE_NOT_FOUND mesmo com a tabela criada | O editor de consultas está no banco default | Escolher o banco no seletor, ou qualificar na consulta com FROM delphi.avaliacoes |
| Float types are not supported ao gravar no DynamoDB | O Python devolve float e o DynamoDB não aceita | Converter o número para Decimal antes de gravar |

### DASHBOARD E AUTENTICAÇÃO

| SINTOMA | CAUSA RAIZ | CORREÇÃO |
|---|---|---|
| O botão Sair cai em página de erro do Cognito | O logout_uri que a página envia não está na lista LogoutURLs do cliente | Cadastrar a URL de saída no cliente do Cognito. Ela é separada da URL de retorno, e o console não avisa que está faltando |
| O áudio do boletim dá AccessDenied | O bucket de áudio não tem política autorizando o CloudFront, mesmo com o OAC anexado na origem | A política do bucket é por bucket, então ter configurado a do dashboard não cobre a do áudio |
| AccessDenied em XML, mesmo com a política do bucket correta | O bucket é criptografado com SSE-KMS e a chave não conhece o CloudFront | Liberar kms:Decrypt para o serviço cloudfront.amazonaws.com na política da chave, com a condição AWS:SourceArn |
| A raiz do site dá AccessDenied, mas /index.html funciona | Falta definir o documento raiz | Configurar Default root object como index.html. Isso vale também depois do login, porque o provedor devolve o usuário para a raiz |
| Erro 401 depois de logar, com o token válido | O CloudFront está descartando o cabeçalho Authorization | Aplicar a política de origem AllViewerExceptHostHeader no comportamento /api/* |
| Erro 401 usando o access token | O campo aud só existe no ID token | Usar o id_token na troca do código |
| Erro 403 em toda requisição POST | O comportamento do CloudFront só permite GET e HEAD | Permitir todos os métodos no comportamento /api/* |
| O dashboard serve a versão antiga depois do upload | Cache do CloudFront | Invalidar /* depois de cada envio |
| A tela de login e o dashboard aparecem empilhados na mesma página | Uma regra de CSS com display vence o atributo hidden do HTML | Declarar [hidden]{display:none!important} no começo da folha de estilo |
| O layout estoura a largura no celular | Um item de grid maior que a coluna empurra a página | Declarar min-width:0 nos filhos do grid |

### ORQUESTRAÇÃO E AGENDAMENTO

| SINTOMA | CAUSA RAIZ | CORREÇÃO |
|---|---|---|
| AccessDeniedException: not authorized to access the Log Destination, ao criar a máquina de estados | O Step Functions usa vended logs, que exigem permissões de entrega de log e não as do grupo de logs | Acrescentar logs:CreateLogDelivery e as permissões parecidas, com Resource: "*" |
| The JSONPath '$.empresa.S' could not be found | A Query devolve JSON tipado e só traz os campos que existem no item | Dar ao item o próprio identificador como atributo, ou extrair com States.ArrayGetItem(States.StringSplit(...)) |
| A partição sai gravada com a data errada | A função roda em UTC, e às 22h de Brasília já é o dia seguinte em UTC | Calcular a data no fuso de São Paulo quando o evento não trouxer uma data pronta |
| O grupo "Em todas as funções" não aparece na busca de métricas | A busca do CloudWatch só devolve métricas que tenham dimensão | Navegar manualmente em Todas as métricas, Lambda, Em todas as funções |
| A chave do KMS sobra na conta depois de derrubar a pilha | O apelido da chave foi apagado junto com a pilha, mas a chave tem DeletionPolicy Retain, então ela fica órfã e sem nome | Marcar o apelido também como Retain, e procurar a chave pela descrição quando o apelido já tiver sumido |

---

## 14. Glossário de conceitos

API (Application Programming Interface): contrato de comunicação entre sistemas,
que define quais operações podem ser solicitadas e o formato de pedido e
resposta, sem expor a implementação interna.

RAG (Retrieval-Augmented Generation): em vez de mandar todo o acervo para o
modelo, busca os trechos mais próximos da pergunta em significado e manda só
eles. Sai mais barato, é mais preciso e permite citar a fonte.

Embedding: representação de um texto como uma lista de números que captura o
significado dele. Textos parecidos viram números parecidos, mesmo sem ter palavra
em comum.

Vector store: onde os embeddings ficam guardados e são procurados por
proximidade.

Injeção de prompt: ataque em que o conteúdo lido pelo sistema contém instruções
dirigidas ao modelo, tentando fazer com que ele ignore as instruções originais.

Guardrail: camada de filtragem aplicada pelo Bedrock sobre a entrada e a saída,
independente do que o prompt diga.

Máquina de estados: desenho do processo onde cada caixa é uma etapa e cada seta
diz o que vem depois. O serviço guarda o resultado de uma etapa e entrega na
seguinte, de modo que nenhuma função precisa saber quem vem depois dela.

Map: etapa que pega uma lista e roda o mesmo trecho uma vez para cada item da
lista, ao mesmo tempo.

Choice: etapa que olha um campo e escolhe por onde o fluxo deve seguir.

Retry e Catch: o Retry repete a etapa que falhou, esperando cada vez mais entre
as tentativas. O Catch decide para onde ir quando as tentativas acabaram.

Vended logs: modo em que um serviço da AWS entrega o log direto ao CloudWatch.
Exige permissões de entrega de log, e não as permissões do grupo de logs.

JSON Lines: formato em que cada linha do arquivo é um objeto JSON completo, sem
colchetes em volta. É o que o Glue e o Athena esperam encontrar.

Partição: pasta cujo nome carrega um valor, como data=2026-11-30. O Athena lê só
as pastas que a consulta pede, o que reduz o volume varrido. O nome da partição
não pode coincidir com o nome de um campo.

OAC (Origin Access Control): mecanismo pelo qual o bucket do S3 só aceita pedido
assinado por uma distribuição específica do CloudFront.

SSE-KMS: criptografia do conteúdo no S3 com uma chave que você controla. Quem lê
precisa de duas autorizações, uma para ler o objeto e outra para descriptografá-lo.

PKCE: extensão do OAuth em que o cliente prova a posse de um segredo gerado na
hora, sem precisar guardar um segredo fixo. É o que permite login seguro em uma
página estática.

JWT (JSON Web Token): token de autenticação que carrega informações de forma
verificável criptograficamente, sem precisar consultar um banco de dados a cada
requisição.

Média bayesiana: cálculo que puxa a média de uma amostra pequena na direção da
média do grupo, na proporção do quanto aquela amostra é pequena.

Intervalo de Wilson: cálculo que dá o piso que uma proporção observada sustenta
com determinada confiança. Com 2 acertos em 2 avaliações, os 100% aparentes
sustentam apenas 34%.

Cota aplicada: o limite que de fato vale para a sua conta, que pode ser diferente
do limite padrão do serviço.

Targeted Sentiment: análise que, além do sentimento, diz a qual entidade aquele
sentimento se refere. Ela mede o sentimento ligado à palavra no contexto imediato,
e não a situação descrita na frase inteira.

Shrinkage: nome do efeito de puxar um valor extremo na direção da média, que é o
que a média bayesiana faz com a nota de quem tem poucas avaliações.

---

## 15. Limites conhecidos e notas para o futuro

### LIMITES ASSUMIDOS

1. A camada de IA generativa não entrou em operação. O resumo executivo
   escrito por modelo, a Knowledge Base com RAG e o chat em linguagem natural
   foram projetados, com o guardrail configurado e o vector store escolhido,
   mas a conta ficou com a cota de inferência do Bedrock aplicada em zero para
   todos os modelos, de todos os fornecedores, e o pedido de liberação não foi
   atendido a tempo. A arquitetura foi desenhada justamente para que isso não
   parasse o resto do sistema.
2. O sistema de origem tem três defeitos que só o template corrige, que são o
   botão Sair quebrado, o bucket de áudio sem política e a política gerenciada
   anulando o menor privilégio do papel do Step Functions. Quem implantar
   pelos templates não herda nenhum dos três, mas quem olhar a conta de origem
   ainda vai encontrá-los.
3. O Amazon Polly está implementado mas fora do fluxo diário. A função existe,
   foi testada e grava o MP3 no bucket, mas não entra na execução porque
   depende do resumo, que não existe.
4. A integração com canais próprios de satisfação de grandes empresas não foi
   feita. Cada canal é uma API diferente, muitos exigem contrato e não existe
   padrão entre eles.
5. A coleta não é incremental. Ela sempre traz as 60 avaliações mais recentes,
   de modo que duas execuções no mesmo dia recontariam as mesmas avaliações.
6. Não existe versionamento de prompt nem medição de qualidade do resumo.
7. O ambiente é único, ou seja, não existe separação entre desenvolvimento e
   produção.
8. A rotação automática das chaves de API não é possível, porque os
   fornecedores não oferecem API para gerar chave nova.

### O QUE ENTRARIA EM UMA VERSÃO SEGUINTE

1. Implementar a função de resumo pela Converse API com o guardrail anexado, e
   acrescentar dois estados novos na máquina, Resumir e Narrar, depois do
   Analisar. O resto do fluxo não mudaria.
2. Montar a Knowledge Base sobre o S3 Vectors, com o Titan Text Embeddings
   indexando o histórico.
3. Implementar a função de chat e a seção Perguntar no dashboard, mostrando os
   trechos que embasaram cada resposta.
4. Avaliar o chat como agente, com tool use, em que o modelo decidiria chamar
   uma ferramenta para coletar uma empresa ainda não monitorada, sob demanda.
   Isso exigiria um Choice no começo da máquina para executar uma empresa só,
   e um campo pausado no item de configuração. Sem esse campo, cada pergunta
   viraria uma empresa coletando todo dia, e a cota da API externa estouraria
   em poucas semanas.
5. Colocar uma fila SQS entre a coleta e a análise, para absorver pico de
   volume.
6. Implementar coleta incremental por data da avaliação.
7. Separar contas por ambiente.
8. Configurar federação de identidade no Cognito.
9. Criar alarme sobre a métrica de intervenção do guardrail.
10. Implementar checagem de duplicidade na função de coleta, além da
    deduplicação por review_id que já existe.
11. Revisar a política de retenção dos dados antes de operar com avaliação
    real de cliente, já que avaliação pública traz nome e foto de quem
    escreveu.
