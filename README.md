# PipeTrack 4D — Acompanhamento de Desmontagem e Montagem de Tubulação

Painel web (Flask) que acompanha os projetos da pasta do app. O painel usa **somente**:

| Fase | Desenho exibido e usado no relatório | Itens acompanhados |
|---|---|---|
| **Desmontagem** | PDF da subpasta `DESENHO DE REFERÊNCIA` do projeto (trecho existente) | Itens do plano de corte: **Corte 1**, **Corte 2** e **Retirada do trecho** (com o peso indicado no plano de corte) |
| **Montagem** | Projeto em **DWG**, lido pelo **PDF plotado** desse DWG na pasta do projeto | Tubulação do projeto, pelas etapas Fabricação 20 · Montagem 40 · Soldagem 20 · END 10 · Teste Hidrostático 5 · Liberação Final 5 |

Nas duas fases, o painel também mostra o **modelo 3D** do projeto. O modelo é feito com os sólidos 3D do próprio DWG, exportados pelo AutoCAD instalado na máquina. A **tubulação muda de cor conforme o avanço** da fase selecionada (veja a seção 5).

O avanço é lançado pela equipe na planilha `APP_3D/controle_avanco.xlsx`. O app não gera dados de exemplo, não estima medidas e não cria itens ou geometria que não estejam nos desenhos.

---

## 1. Como iniciar

Dê duplo clique em **`iniciar_pipetrack.bat`**. O script:

0. sincroniza com o GitHub: envia o avanço lançado neste computador e puxa a última versão (veja a seção 1a);
1. cria o ambiente `.venv` e instala as dependências, se faltarem;
2. encerra um servidor antigo que esteja usando a porta 5000;
3. inicia o servidor e abre o navegador em <http://127.0.0.1:5000>;
4. ao encerrar com **CTRL+C** (responda **N** à pergunta do Windows), envia o avanço lançado ao GitHub.

Para iniciar manualmente:

```bat
.venv\Scripts\python.exe app.py                    :: http://127.0.0.1:5000
.venv\Scripts\python.exe app.py --host 0.0.0.0     :: acesso pela rede
.venv\Scripts\python.exe app.py --port 8080 --debug
```

As dependências (`requirements.txt`) são Flask, openpyxl, pypdfium2, Pillow e reportlab. Na rede corporativa, instale com `pip install --use-feature=truststore -r requirements.txt`.

---

## 1a. Usar em casa e na empresa (GitHub)

Repositório: <https://github.com/matheusellercruz-a11y/app_3D> (**público**: tudo que vai para lá fica visível).

**Sincronização automática** (`tools/sincronizar.ps1`, chamada pelo `iniciar_pipetrack.bat`):

- **Ao abrir o app**, o avanço lançado neste computador é enviado. Depois a última versão é puxada: melhorias de código e o avanço lançado no outro computador.
- Antes de atualizar, uma cópia da planilha local vai para `uploads\backup\controle_avanco_antes_atualizar_*.xlsx`.
- **Ao fechar com CTRL+C**, o avanço é enviado. Se fechar a janela no **X**, o envio acontece na próxima abertura.
- **Sem internet ou sem Git**, o app abre com a versão local.
- **Com a planilha aberta no Excel**, a sincronização é pulada. Feche o Excel antes de abrir o app.
- **Regra: lance avanço em um computador por vez.** Se houver lançamento nos dois antes de sincronizar, fica a planilha do GitHub e a do computador vai para o backup acima. A janela avisa em vermelho.

**Versões e volta para a anterior**

- A cada melhoria, o código é enviado ao GitHub com uma tag `versao-AAAAMMDD-HHMM`. A lista fica em *Tags* no GitHub, e cada tag tem um link para baixar o .zip.
- **`voltar_versao.bat`** mostra as versões, pergunta qual usar (Enter = a anterior) e pede confirmação.
  - Só o código volta. A planilha de avanço e os arquivos de inicialização (`iniciar_pipetrack.bat`, `tools\`) ficam como estão.
  - A versão de antes fica guardada na tag `backup-AAAAMMDD-HHMM`, e dá para voltar a ela pelo mesmo `voltar_versao.bat`.

**Preparar outro computador (uma vez)**

1. Instale o **Python 3.10+** (python.org, marcando *Add python.exe to PATH*) e o **Git for Windows** (git-scm.com).
2. Baixe o projeto. No *Prompt de Comando*, dentro da pasta onde quer guardar:
   `git clone https://github.com/matheusellercruz-a11y/app_3D.git "APP 3D"`
3. Dê duplo clique em `APP 3D\iniciar_pipetrack.bat`. No primeiro envio, o navegador pede login no GitHub. O login fica salvo no Windows.

Os modelos 3D já vêm prontos do GitHub. Em um computador sem AutoCAD o painel 3D funciona normalmente; só não é possível gerar o modelo de um DWG novo.

---

## 2. Estrutura de pastas

```
APP 3D/
├── PJ-USIMINAS-UMSA-0054 - REDE LDG 05 CALDEIRA 140 DN1200 - SAL-15/
│   ├── DESENHO DE REFERÊNCIA/ZU8300M0001131.pdf      -> desmontagem
│   ├── PJ-USIMINAS-UMSA-0054 - ... .dwg              -> montagem (projeto)
│   └── PJ-USIMINAS-UMSA-0054 - ... .pdf              -> plotagem do DWG (exibida)
├── PJ-USIMINAS-UMSA-0055 - .../                      (mesma organização)
├── PJ-USIMINAS-UMSA-0056 - .../                      (mesma organização)
├── APP_3D/
│   ├── controle_avanco.xlsx      planilha de controle (avanço)
│   ├── cache_desenhos/           imagens das páginas dos PDFs (geradas automaticamente)
│   ├── modelos_3d/               modelo 3D de cada projeto (.glb + .json), gerado do DWG pelo AutoCAD
│   └── relatorios/               cópia de cada relatório emitido
├── reports/                      relatórios PDF emitidos (download)
├── uploads/backup/               versões anteriores da planilha e do app
├── logs/pipetrack.log
├── app.py                        servidor e API
├── core/
│   ├── config.py                 caminhos, fases, etapas, faixas de status, marca
│   ├── projetos.py               leitura das pastas PJ-USIMINAS-* e conversão das páginas
│   ├── controle.py               planilha de controle: criação, leitura e cálculos
│   ├── modelo3d.py               DWG -> AutoCAD -> STL -> GLB; identificação da tubulação
│   ├── autocad/exportar_solidos.lsp   script executado no AutoCAD Core Console
│   └── reports.py                relatório PDF por fase
├── templates/index.html
└── static/ (css, js, imagens da marca, bibliotecas)
```

### Como o app encontra os arquivos de cada projeto

- **Projeto:** cada pasta cujo nome começa com `PJ-USIMINAS-`. O código, por exemplo `PJ-USIMINAS-UMSA-0054`, é o início do nome; o restante do nome é exibido como "Rede".
- **Desmontagem:** todos os PDFs da subpasta `DESENHO DE REFERÊNCIA`.
- **Montagem (DWG):** o `.dwg` cujo nome começa com o código do projeto.
- **Montagem (plotagem):** o `.pdf` da pasta do projeto cujo nome começa com o nome do DWG. Por exemplo, `...SAL-14.dwg` corresponde a `...SAL-14-Layout1.pdf`.

O painel mostra avisos quando:
- falta algum desses arquivos;
- o DWG foi salvo mais de 15 minutos depois da plotagem (a plotagem pode estar desatualizada);
- há outros DWGs na pasta, que não são usados.

> **Por que a plotagem?** O DWG é um formato proprietário da Autodesk. O app mostra e usa no relatório o PDF plotado a partir do DWG. **Sempre que o DWG for alterado, plote o PDF de novo**, com o mesmo nome, na pasta do projeto.

---

## 3. Planilha de controle — `APP_3D/controle_avanco.xlsx`

Quando a planilha não existe, o app a cria com os dados transcritos dos desenhos e todo o avanço em **0%**. Depois disso, vale o que está na planilha. As células verdes são de preenchimento.

| Aba | Conteúdo |
|---|---|
| **Projetos** | Dados transcritos dos desenhos, com a coluna **Fonte** indicando de onde cada valor foi lido: título do carimbo, desenho de referência, título do desenho de referência, diâmetro e peso do plano de corte |
| **Desmontagem** | Uma linha por item do plano de corte (Corte 1, Corte 2, Retirada do trecho), com Avanço (%), Início Previsto, Data Prevista, Início Real, Data Realizada e Observação |
| **Montagem** | Uma linha por tubulação do projeto, com o % de cada etapa, as mesmas datas e Observação |
| **Etapas** | Pesos das etapas da montagem (padrão 20/40/20/10/5/5) |
| **Parametros** | Data de corte (vazia = data de hoje) |
| **LEIA-ME** | Instruções resumidas |

Para editar, abra a planilha na pasta, altere e **salve**: o painel percebe a mudança em até 15 segundos. Outra opção é usar o botão **Enviar** do painel; a planilha é validada antes de substituir a atual, e a anterior vai para `uploads/backup`. Se a planilha for salva com erro, o painel mostra o aviso e continua exibindo a última versão válida.

### Transcrição inicial (lida dos PDFs das pastas)

| Projeto | Desenho de referência | Diâmetro | Peso informado no plano de corte |
|---|---|---|---|
| 0054 | ZU-8300-M-0001131 (nota 2 da folha 01/02) | 1200 mm | PESO APROXIMADO TUBULAÇÃO VELHA: TRECHO 1: 1870KG |
| 0055 | ZU-8300-M-0001179 (nota 2 da folha 01/02) | 1200 mm | PESO APROXIMADO TUBULAÇÃO VELHA: TRECHO 1: 2685KG |
| 0056 | ZU-8300-M-0001179 (arquivo da pasta; a folha não cita desenho de referência) | 800 mm | PESO APROXIMADO: 375KG |

---

## 4. Cálculos

| Indicador | Regra |
|---|---|
| Avanço do item (desmontagem) | % lançado na planilha |
| Avanço do item (montagem) | Σ(% da etapa × peso) / Σ pesos (aba Etapas) |
| Avanço do projeto na fase | Média simples dos itens. Os desenhos não definem pesos entre itens, por isso o app não os inventa |
| Avanço da fase (todos os projetos) | Média simples dos projetos com itens na aba da fase |
| Planejado | Linear entre Início Previsto e Data Prevista, na data de corte. Sem as duas datas, não é calculado ("–") |
| Desvio | Avanço − Planejado (p.p.) |
| Atrasado | Data Prevista anterior à data de corte e avanço < 100% |
| Status | 0% Não Iniciado · 1–30% Baixo Avanço · 31–70% Médio Avanço · 71–99% Alto Avanço · 100% Concluído |

---

## 5. Usando o painel

- **Fase:** seletor *Desmontagem* / *Montagem* na barra de seleção. Ele troca o desenho exibido, os itens, os indicadores e o relatório.
- **Projeto:** "Todos os projetos" ou um projeto específico. Clicar numa linha do resumo também seleciona o projeto. A seleção fica no endereço da página (`#fase=montagem&projeto=...`) e pode ser compartilhada.
- **Desenho:** a página do PDF é exibida sem alterações.
  - Para aproximar: role o mouse, dê duplo clique ou use os botões; acima de 100%, a imagem em alta resolução é carregada.
  - Para mover: arraste.
  - Os botões de página aparecem quando a plotagem tem mais de uma folha.
  - **PDF** abre o arquivo original.
- **Dados do desenho:** os valores transcritos, com a fonte de cada um.
- **Relatório de Desmontagem / Montagem:** gera o PDF da fase selecionada, para o projeto escolhido ou para todos. O relatório contém:
  - capa com o resumo;
  - **uma página por projeto, no formato do painel**: no cabeçalho, o projeto e o avanço da fase; à esquerda, a imagem do 3D e os dados do desenho; à direita, os cartões de avanço por trecho, com barras e o % de cada atividade. Nos projetos com boosters, os 3D saem lado a lado e os cartões ficam agrupados por booster;
  - notas resumidas (como o avanço é calculado e as limitações dos modelos 3D) e a lista dos arquivos usados.

  As folhas dos desenhos não entram no relatório; elas continuam na aba **Desenho (PDF)** do painel.

---

## 5b. Montagem por trecho (lançamento no painel)

Os **trechos de montagem** foram marcados pelo usuário sobre o modelo 3D, entre as linhas de corte: 0054 e 0055 em 11/12/2026, 0056 em 14/12/2026. Cada trecho corresponde às peças do DWG entre essas linhas; os limites das peças coincidem com as linhas marcadas.

| Projeto | Trecho | Peças do DWG (handle) |
|---|---|---|
| 0054 | Trecho 1 - curva | 3A884 (curva) |
| 0054 | Trecho 2 - reto | 1CA56 (reto 4.372 mm) |
| 0054 | Trecho 3 - curva | 2CFFD + 2CFE8 + 2D001 (carretel 592 + curva + carretel 592) |
| 0055 | Trecho 1 - curva | 1773F + 17733 + 17736 (carretel 604 + curva + carretel 604) |
| 0055 | Trecho 2 - reto | 17743 (reto 3.700 mm) |
| 0055 | Trecho 3 - curva | 1DADF + 1DADC + 1DAE7 (carretel 604 + curva + carretel 604) |
| 0056 | Trecho 1 - curva | 104C2 + 104BA + 12631 (anel 143 + carretel 299 + curva inferior), até o início da redução 104C6 |
| 0056 | Trecho 2 - reto | 32DAC + 10416 (dois retos inclinados) |
| 0056 | Trecho 3 - curva | 12627 + 103F4 + 32657 (curva superior + carretel 840 + flange), até a peça 32653 |

No 0056 ficam **fora dos trechos**: a redução da ponta inferior (104C6, 104BE), a ponta superior depois do flange (32653) e o ramal DN500 (1265F, 12677, 1266E). A marca pequena do usuário separa o ramal na junção com o tubo principal.

**Atividades de cada trecho:** Posicionamento, Ajuste e Solda. O avanço do trecho é a média ponderada das três, com os pesos da aba **Atividades**. Como nenhum peso foi informado, os três valem igual.

**Como lançar.** Escolha a fase **Montagem** e o projeto. O painel **Lançar avanço por trecho** fica ao lado do modelo 3D:

1. Para cada atividade, arraste o controle deslizante, digite o % ou use os atalhos 0 / 50 / 100.
2. O cartão e o modelo 3D mostram na hora o novo % e a nova cor do trecho, com a marca "não salvo".
3. Clique em **Salvar avanço**. Os valores vão para a aba **Trechos** da planilha, e cada alteração é registrada na aba **Historico** (data e hora, trecho, atividade, de/para).

**Atalhos entre o 3D e os cartões:**
- Clicar numa peça de um trecho no modelo 3D (ou no nome dele na legenda) leva ao cartão daquele trecho.
- Passar o mouse sobre um cartão realça o trecho no 3D.

**Na planilha:** a planilha precisa estar **fechada no Excel** para salvar pelo painel; se estiver aberta, o painel avisa. O avanço também pode ser lançado direto na aba Trechos.

**Cálculo:** o avanço de montagem do projeto é a média simples dos trechos. Um projeto novo, sem trechos na aba Trechos, usa a aba **Montagem**, com as etapas.

**Trechos novos no código:** ao abrir, o app acrescenta à aba Trechos os trechos da semente (`core/controle.py`, `SEMENTE_TRECHOS`) de projetos que ainda não têm nenhum. Antes, faz backup da planilha em `uploads\backup`. Linhas existentes nunca são alteradas.

**Cores no 3D (fase Montagem):** cada trecho fica na cor da faixa do seu próprio avanço. As peças fora dos trechos ficam translúcidas.

**Novo trecho:** acrescente uma linha na aba Trechos com o projeto, o nome e as peças do DWG. O código de cada peça aparece ao passar o mouse sobre a tubulação no 3D.

## 5d. Desmontagem por trecho e modelo 3D do desenho de referência

Os **trechos de desmontagem** do 0054 e do 0055 foram marcados pelo usuário em 14/12/2026, com 4 linhas de corte sobre o desenho de referência de cada projeto:
- 0054: ZU-8300-M-0001131;
- 0055: ZU-8300-M-0001179.

Cada trecho é acompanhado em três passos: **Marcação, Corte e Retirada**. Os passos têm pesos iguais (aba **Atividades Desmontagem**), porque nenhum peso foi informado.

| Projeto | Trecho | Peças do modelo |
|---|---|---|
| 0054 | Trecho 1 - até a entrada do equipamento | C1 (curvas 3 + 5), R2 (vertical 5000), C2 (curva 6), R3 (horizontal 1500) |
| 0054 | Trecho 2 - saída do equipamento | R4 (vertical 2000), C3 (curva 5) |
| 0055 | Trecho 1 - até a entrada do equipamento | C1 (curva 4 sup.), R2 (vertical EL +8800 → +1500), C2 (curva 4 inf.), R3 (2000), R4 (5500) |
| 0055 | Trecho 2 - saída do equipamento | R5 (vertical 3000), C3 (curva 5) |

**Modelo 3D da desmontagem** (`core/isometrico.py`). Os desenhos de referência são escaneados e não estão em escala; a nota 2 manda conferir as medidas em campo. Por isso o app **não mede nada na imagem** e monta um modelo esquemático só com:
- as cotas e elevações escritas no desenho;
- os ângulos das curvas da lista de material;
- as direções dos eixos do isométrico.

Cada peça guarda a origem da sua medida, que aparece ao passar o mouse sobre ela no 3D. Os retos antes do primeiro corte e depois do último aparecem em cinza, como contexto.

**O que aparece no 3D:**
- Os trechos, cada um na cor da sua faixa de avanço.
- As **4 linhas de corte** marcadas pelo usuário, como anéis magenta no limite das peças.
- O **equipamento a ser removido futuramente**, em lilás.

**Limitações, mostradas no painel e no PDF:**
- O raio das curvas gomadas não está no desenho: as curvas são desenhadas com raio **esquemático** de 1 × DN, menor onde o reto entre duas curvas é curto (no 0054, curvas 7 e 3 + 5 com 868 mm).
- **0054, contexto fora dos trechos:**
  - a chegada da LDG DN 1200 na EL 8850 e a curva 4;
  - o reto de 4000 que desce a 45° (queda de 2828 = 4000 × sen 45°) até a curva 7 (SAL-15);
  - a saída BFG com a cota 13200 até o item 9, e a continuação com as cotas 1500, 12000, 15300, 16500 e 1300 até a torre "CONT. EM A" (R7 a R11).
  - O comprimento do pedaço da LDG antes da curva 4 é **ilustrativo** (marcado como estimado).
  - A linha LDG da parte de cima da folha (cotas 18000, 13000, 14700, 16200 e 3000) não aparece, porque a distância entre ela e este trecho não está cotada.
- **0054, suportes:** as medidas são **esquemáticas**. Na linha BFG, os suportes ficam nas marcas das cotas: fim da 3200, item 9, fim da 12000 e da 15300, e torre "CONT. EM A". Os da região das curvas (LDG perto da curva 4 e curvas 3 + 5) estão em posição aproximada lida na folha.
- O equipamento não tem dimensões no desenho e é **esquemático**. A forma é a do desenho: corpo cilíndrico horizontal, face gradeada voltada para a entrada, sobre base. O tamanho vem só das conexões:
  - face frontal no ponto de entrada;
  - topo na elevação da saída;
  - fundo um DN abaixo da entrada;
  - comprimento até um DN além da saída.
- **0055:** a distância entre a entrada e a saída do equipamento **não está cotada**. Foi usada a do 0054 (5200 − 1500 = 3700 mm). Por isso R5, C3 e R6 estão marcados como **estimados** (com `*` no painel). Com a cota real, corrija o ponto `PS`/`P5`/`PF` do 0055 em `ROTAS`; o modelo é gerado de novo sozinho ao abrir o app.

**No painel:** escolha a fase **Desmontagem** e o projeto. O lançamento funciona como na montagem (seção 5b): os valores vão para a aba **Trechos Desmontagem**, e o Historico registra a fase de cada alteração.

**0056:** o plano de corte do projeto (folha XX) dá o trecho entre o CORTE 1 e o CORTE 2: cotas 840, 560 e 2028, curva de 50°, peso aproximado de 375 kg. Cada booster tem o seu trecho a remover, marcado pelo usuário sobre o 3D. Em cada um, o que não está no trecho **permanece** e aparece translúcido no 3D, como "permanece":

| Booster | Trecho removido | Peças do DWG | Linhas marcadas pelo usuário |
|---|---|---|---|
| Booster 1 | Trecho 1 - superior | 32653, 32657, 103F4, 12627, 10416, parte de cima do 32DAC (`32DAC:37-100`) | 14/12/2026: no reto 32DAC, a ~37 % a partir da curva inferior |
| Booster 2 | Trecho 2 - inferior | parte de baixo do 10416 (`10416:0-28`), 32DAC, 12631, 104BA, 104C2 | 15/12/2026: no reto 10416, a ~28 % a partir de baixo, e no início da redução 104C6 (a redução e o 104BE permanecem) |

As posições das linhas nos retos (37 % e 28 %) foram lidas nas imagens do usuário e são **aproximadas**. Para mudar, edite o número na coluna de peças da aba Trechos Desmontagem.

**Boosters idênticos:** o usuário informou em 15/12/2026 que os boosters são iguais e que serão trocados só o **Booster 1** e o **Booster 2**.
- Cada booster tem o seu trecho na aba Trechos Desmontagem, com o nome `Booster N | Trecho ...` (o Booster 2 trocou o trecho superior pelo inferior em 15/12/2026, sem nenhum avanço lançado).
- No painel, cada booster tem o **seu próprio 3D**, lado a lado (empilhados em telas estreitas), com a cor do seu avanço.
- O lançamento fica agrupado por booster.
- No relatório PDF, as imagens dos dois 3D saem lado a lado.
- O avanço já lançado antes da separação ficou no **Booster 1**; o Booster 2 começa em 0 %.

O Booster 3 e o trecho inferior do Booster 1 foram retirados (`REMOCOES_TRECHOS_DESM` em `core/controle.py`). A migração apaga essas linhas só se estiverem sem lançamento; uma linha com algum % ou data fica na aba e o log registra o aviso.

O ramal DN 500 (1265F, 12677, 1266E) **permanece**, conforme informado pelo usuário, e aparece translúcido.

**Parte de uma peça:** na coluna de peças, `HANDLE:a-b` é a parte da peça entre a % e b % do seu eixo, contada a partir da ponta mais baixa. No 3D, cada parte toma a cor do seu trecho, e o que sobra da peça aparece translúcido, fora dos trechos.

**Trecho dividido:** a linha antiga do trecho virou as duas novas, que herdaram os % já lançados. A Observação de cada uma registra a divisão.

**Itens antigos:** as linhas Corte 1, Corte 2 e Retirada da aba Desmontagem dos três projetos foram retiradas na migração, porque estavam sem nenhum lançamento. Os trechos substituem esses itens.

## 5c. Tema claro ou escuro

O botão **Tema claro / Tema escuro**, no topo, alterna a aparência do painel e do modelo 3D. A escolha fica guardada no navegador. As cores das faixas de avanço são as mesmas nos dois temas, e o relatório PDF não muda.

---

## 5a. Modelo 3D

**De onde vem.** O app usa o `accoreconsole.exe` do AutoCAD instalado (hoje, AutoCAD 2014) para abrir uma **cópia** do DWG. O script [core/autocad/exportar_solidos.lsp](core/autocad/exportar_solidos.lsp) faz o seguinte:
- destrava as layers e explode os blocos, só na memória;
- exporta cada sólido 3D (3DSOLID) para STL, nas coordenadas do desenho;
- descarta o desenho no final, sem modificar o DWG original.

Depois disso, o app junta os sólidos em `APP_3D/modelos_3d/<código>.glb` e grava os metadados em `<código>.json`.

**Quando é gerado.**
- Automaticamente, em segundo plano, ao iniciar o app e sempre que o DWG for salvo de novo. Leva de 1 a 4 minutos por projeto, e o painel mostra o andamento.
- Pelo botão **Gerar de novo**, embaixo do modelo.
- Para desligar a conversão automática, use `PIPETRACK_AUTO_3D=0`. Se o AutoCAD estiver em outra pasta, use `PIPETRACK_AUTOCAD=<caminho do accoreconsole.exe>`.

**Como a tubulação é identificada.** É o grupo de sólidos (mesma layer e cor do DWG) que contém as peças cuja menor dimensão corresponde ao **diâmetro informado no plano de corte** (aba Projetos), com tolerância de 97% a 110%. Resultado atual:

| Projeto | Tubulação no DWG | Sólidos da tubulação | Sólidos no modelo |
|---|---|---|---|
| 0054 | layer ID05, cor 2 | 7 | 2.399 |
| 0055 | layer ID05, cor 2 | 9 | 2.416 |
| 0056 | layer 0, cor 2 | 14 | 1.376 |

Os demais sólidos (estrutura, andaime, acessórios) aparecem em cinza como contexto. O seletor no visualizador os deixa transparentes, opacos ou ocultos.

**Cor da tubulação.** É a cor da faixa de avanço do projeto na fase selecionada: cinza 0% · vermelho 1–30% · amarelo 31–70% · azul 71–99% · verde 100%. A legenda mostra a faixa atual por escrito, e o painel atualiza a cor sozinho quando a planilha é salva.

**Desmontagem.** O desenho de referência é um PDF 2D (digitalizado), então o modelo 3D das duas fases vem do DWG do projeto. É ele que modela o trecho, com o plano de andaime, escoramento e corte. O PDF de referência continua disponível na aba **Desenho de referência (PDF)**.

**Relatório.** O PDF inclui, para cada projeto, a imagem do modelo 3D com a tubulação na cor do momento da emissão. A imagem enquadra os trechos (como o botão de alvo do painel), e a vista da tela volta ao que estava depois da captura.

---

## 6. Novo projeto

1. Crie a pasta `PJ-USIMINAS-UMSA-XXXX - <nome da rede>` na pasta do app.
2. Coloque nela o DWG, o PDF plotado do DWG e a subpasta `DESENHO DE REFERÊNCIA` com o PDF do desenho existente.
3. Na planilha de controle, acrescente as linhas do projeto nas abas **Projetos**, **Desmontagem** e **Montagem**, com os dados lidos dos desenhos e a fonte de cada um.

O painel mostra o projeto assim que a pasta existir, com avisos indicando o que faltar.

---

## 7. Problemas comuns

| Sintoma | Causa e solução |
|---|---|
| Página não carrega | Feche janelas antigas do servidor e rode `iniciar_pipetrack.bat` (ele encerra o servidor antigo da porta) |
| "Erro na planilha" | Valor inválido, como um percentual com texto ou uma data fora do formato DD/MM/AAAA. A mensagem indica a aba e a linha |
| Desenho de montagem desatualizado | Plote de novo o PDF a partir do DWG, com o mesmo nome |
| "PDF plotado não encontrado" | O nome do PDF precisa começar com o nome do DWG |
| Modelo 3D "Falha ao gerar" | Veja `APP_3D/conversao_3d/<código>/console.log`. O DWG precisa ter sólidos 3D no espaço do modelo, e o AutoCAD precisa abrir sem pedir licença |
| Tubulação "não identificada" no 3D | Confira o diâmetro na aba Projetos: ele precisa corresponder ao diâmetro externo modelado no DWG |
| Modelo 3D não aparece (navegador) | O navegador precisa ter WebGL. Use a aba PDF como alternativa |
| Detalhes de execução | `logs/pipetrack.log` |

A versão anterior do app (painel com TAGs, modelo 3D e dados de exemplo) está guardada em `uploads/backup/versao_anterior_20261211.zip`.
