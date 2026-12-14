# Arquitetura e roteiro até a v1.0.0

Documento de estudo que consolida como o `mysvg` deve ser implementado para
chegar a uma v1.0.0 sólida. Baseado em Potrace (Selinger), VTracer
(visioncortex), `image`/`imageproc`/`kurbo` do ecossistema Rust e na
arquitetura pública atual do VTracer.

> **Decisão central:** construir o **core próprio** do `mysvg` (pipeline em
> estágios sobre IRs próprias), reutilizando apenas peças maduras e
> permissivas do ecossistema (`image` para decodificação; ponto avaliado
> para `kurbo`). Não embrulhar o crate `vtracer` como motor: isso
> importaria outro projeto inteiro, com API própria e licenças/rumo
> próprios, e destruiria o objetivo do projeto (biblioteca nossa,
> reutilizável, com identidade pública própria).

## 1. O que os sistemas de referência ensinam

### 1.1 Potrace (Peter Selinger) — excelência monocromática

- Entrada **binária** (preto/branco). Decomposição de caminho sobre a grade
  de cantos do pixel, com *turn policies* para cantos ambíguos (padrão
  `minority`).
- **Polígono ótimo O(n²)** (`opttolerance`, padrão 0.2) e suavização por
  `alphamax` (padrão 1; 0 = polígono puro, > 4/3 = tudo suave).
- `turdsize` (padrão 2) remove speckles por área do caminho fechado.
- Qualidade de curva excelente, mas: binário apenas, O(n²) limita imagens
  grandes, e o solver ótimo não escala para cor/foto.
- **Lição para o `mysvg`:** a decomposição de fronteira orientada é a base
  correta; `turdsize`/`alphamax`/`opttolerance` são conceitos que merecem
  equivalentes (`remove_noise`/`smoothing`/`tolerance` já previstos).

### 1.2 VTracer (visioncortex) — referência de arquitetura moderna

Pipeline linear **O(n)** (vs O(n²) do Potrace), com clustering hierárquico
de cor, empilhamento de camadas (painter's algorithm) sem buracos e curva
por remoção de escada + simplificação + spline.

Arquitetura pública atual (vamos espelhar os conceitos, não o código):

```text
image -> Frontend -> ColorFitter -> Compositing -> Optimizer -> SvgWriter -> SVG
                      (Segmentation)                (VectorDoc)
```

- **Frontend** (`Frontend::segment`) — produz `Segmentation`: camadas
  ordenadas (`Layer { paint, mask }`) bottom-to-top. Implementações:
  clustering hierárquico de cor, binário por threshold, watershed.
- **ColorFitter** — reescreve as cores das camadas (identidade, paleta
  fixa, quantização automática k-means/median-cut em OKLab).
- **Compositing** — `Stacked` (traça contornos fechados independentes,
  robusto, pode abrir frestas entre vizinhos suavizados) ou `Mosaic`/
  `Cutout` (fronteira compartilhada ajustada uma única vez: sem frestas)
  via `CurveFitter::fit_open/fit_closed`.
- **CurveFitter** — pixel exato, polígono (Douglas-Peucker simétrico),
  spline (cantos + mínimos quadrados cúbicos sobre o contorno denso, com
  reparametrização por Newton-Raphson e divisão recursiva no maior erro).
- **CurvePass** (simplificação à la paper.js) roda **antes** de montar os
  paths — simplificar depois reabriria frestas.
- **OptimizerPass** sobre `VectorDoc` (quantizar coordenadas, remover
  segmentos redundantes) + **SvgWriter** (relativo/absoluto como couber,
  shorthands `h/v/s`, precisão controlada, agrupamento por fill).
- Tamanho de saída é **métrica com budget testado** contra amostras golden.

### 1.3 Ecossistema Rust avaliado

| Peça | Veredito |
|---|---|
| `image` (image-rs) | **Adotar** para decodificação (PNG/JPEG/WebP/BMP/GIF/TIFF via features), atrás do caminho `trace(path)`. Manter uma API sobre pixels crus (`ColorImage`-like próprio) para consumidores que já decodificaram. |
| `vtracer` (crates.io 0.6.x) | **Não adotar como motor.** Serve como referência de qualidade/oráculo em testes comparativos. Embrulhá-lo importaria API/rumo de outro projeto. |
| `visioncortex` (motor do VTracer) | **Referência de algoritmo**, não dependência: clustering hierárquico e walker são ideias; implementar as nossas sobre IR própria. |
| `imageproc` | Ferramentas pontuais possíveis (filtros), avaliar sob demanda; não é núcleo. |
| `color_quant` (NEUQUANT) | Alternativa de quantização; avaliar vs k-means próprio em OKLab. |
| `contour` (marching squares, port d3) | Referência de extração de contorno; nossa extração será orientada por região (fronteiras entre labels), não isolinhas de campo escalar. |
| `kurbo` (Linebender) | **Candidato forte** para matemática de curvas Bézier (área, flatten, offset); avaliar quando o `CurveFitter` spline entrar. Não acoplar cedo. |
| `geo` / `geo-types` | Não necessários no núcleo; geometria própria (pontos/curvas) basta. |
| `img2svg` | Não é referência de arquitetura (projeto pequeno, escopo distinto); ignorar como base. |

Licenças: tudo acima é MIT/Apache-2.0, compatível com o MIT do `mysvg`.
Regra permanente: **toda dependência nova precisa de justificativa no PR e
de checagem de licença/manutenção** — biblioteca pública não pode virar
refém de crate abandonado.

## 2. Arquitetura proposta do `mysvg`

Mesmos dois crates de hoje (`mysvg` lib + `mysvg-cli`), com a lib
organizada internamente em estágios espelhando o VTracer, mas com IR e API
nossas:

```text
crates/mysvg/src/
├── lib.rs        API pública: trace / trace_pixels / parse_svg, Error
├── options.rs    VectorizeOptions, VectorizePreset (resolução de preset)
├── raster.rs     RasterImage próprio (pixels RGBA8) + decode (feature "raster";
│                 o nome evita colisão com o crate `image`)
├── segment.rs    Segmentation/Layer/Paint (IR 1) + frontends
├── color.rs      quantização (k-means em OKLab, paleta fixa)
├── contour.rs    extração de fronteiras orientadas por região (path walking)
├── curve.rs      simplificação (Douglas-Peucker) + ajuste cúbico/spline
├── doc.rs        VectorDoc/Shape/MultiPath (IR 2)
├── optimize.rs   passes: quantize (2 casas), remove zero-length, achata retas,
│                 funde colineares e remove a linha de fecho
├── svg.rs        SvgWriter (2 casas, H/V, grouping por fill, determinístico)
└── error.rs      Error
```

### 2.1 API pública (evolução sem quebra do contrato atual)

- `trace(path, &options) -> Result<SvgDocument, Error>` — já existe; passa
  a executar o pipeline (com feature `raster`). Sem a feature, erro claro.
- `trace_pixels(&RasterImage, &options)` — **novo**: para quem já tem os
  pixels (desktop/web/serviço), sem tocar em disco. Essencial para a lib
  ser reutilizável de verdade e testável sem arquivos.
- `parse_svg` — mantido.
- `VectorizeOptions` ganha campos novos quando os estágios entrarem
  (ex.: `mode: Stacked`, `curve_precision`), sempre aditivos; presets
  resolvem defaults por estágio.
- Tudo continua: sem I/O escondido, sem print, sem env, `unsafe` forbidden.

### 2.2 Estágios do pipeline (v1.0)

```text
RasterImage
  -> [1] Pré-processamento: alpha keying (alpha_threshold), invert,
         redução inicial de cor (color_precision)
  -> [2] Frontend (segmentação):
           - BinaryFrontend  (threshold; ideal P&B, logos, scans)
           - ColorFrontend   (clustering hierárquico por cor)
         saída: Segmentation (camadas bottom-to-top)
  -> [3] ColorFitter: snap de paleta / AutoQuantize (max_colors, OKLab)
  -> [4] Compositing Stacked (v1.0): contorno fechado por camada
         (walking -> simplificação -> spline)  [Mosaic/Cutout = pós-1.0]
  -> [5] Optimizer: quantização de coordenadas, limpeza
  -> [6] SvgWriter: <rect> de fundo (entrada opaca), path data compacto,
         <g fill> por cor, viewBox
```

Decisões de desenho importantes:

1. **Camadas, não mapa de labels, como saída do frontend.** No modo
   stacked as camadas se sobrepõem legitimamente (cada cluster fino é
   pintado sobre o pai); um label map achataria isso e perderia informação.
   O `LabelMap` achatado só será derivado se/quando o mosaic entrar.
2. **Speckle é parâmetro de segmentação, não filtro posterior.** No
   VTracer, `good_min_area` decide durante o clustering se um patch pequeno
   é absorvido pelo vizinho (cor média) ou vira camada — muito melhor que
   descartar depois. Nosso `remove_noise` deve mapear para esse papel.
3. **Simplificação de curva antes de montar paths.** Tunnel de `smoothing`
   e `tolerance` atua no estágio de curva; passes de otimização posteriores
   só limpam/quantizam (nunca re-ajustam geometria).
4. **Stacked primeiro, seam-free depois.** Stacked é simples e robusto;
   frestas sub-pixel entre vizinhos são um problema conhecido e aceitável
   na v1.0. Mosaic (`fit_open` de fronteira compartilhada) é melhoria de
   qualidade planejada, não requisito de lançamento.
5. **Orçamento de tamanho como teste.** Cada imagem golden terá budget de
   bytes e de nº de nós; regressão quebra o CI (lição direta do VTracer).
6. **Determinismo:** mesma entrada + mesmas opções ⇒ mesmo SVG, byte a
   byte (ordenação estável de camadas/cores, sem HashMap iterado em saída).

## 3. Mapeamento preset -> estágio

| Preset | Frontend | Cores | Curva | Observação |
|---|---|---|---|---|
| `balanced` | color-cluster | auto (oklab k-means, teto moderado) | spline + simplify moderado | logos/ícones/ilustração |
| `smooth` | color-cluster | menos cores | spline agressiva (`smoothing` alto, `tolerance` alto) | formas orgânicas |
| `detail` | color-cluster | mais cores | simplify leve (`tolerance` baixo) | pixel art, detalhes finos |

Os campos públicos (`colors`, `smoothing`, `tolerance`, ...) continuam
sendo override por campo sobre o preset resolvido.

## 4. Roteiro de implementação (marcos)

### M1 — Núcleo monocromático ponta a ponta *(concluído na 1.0.0)*
- `RasterImage` + decodificação PNG via `image` (feature `raster`).
- `BinaryFrontend`: threshold + `alpha_threshold` + `invert`.
- Extração de fronteira orientada (walking) + `turdsize`-like via área.
- Simplificação Douglas-Peucker + ajuste cúbico simples (cantos preservados).
- `SvgWriter` mínimo (absoluto, 2 casas) + `trace()` ligado.
- **Saída do marco:** `mysvg logo_pb.png` gera SVG legível; testes com
  imagens sintéticas (círculo, quadrado, anel com buraco, duas formas).

### M2 — Cor *(concluído na 1.0.0)*
- Chaveamento de transparência por alfa; em imagens opacas, fundo
  dominante detectado por bins de 5 bits na borda (tolera ruído de JPEG).
  Sem cor dominante, a polaridade vem da luminância média da borda —
  **exceto** quando a borda é predominantemente saturada: ali não existe
  papel de fundo, é uma pintura/foto, e todos os pixels são visíveis. Aplicar
  a polaridade nessa imagem apagava toda a área clara e deixava buracos
  transparentes no SVG (`docs/pexels-steve-13612601.png`: 41 mil pixels
  transparentes, RMSE 95,5; com a regra, zero e RMSE 23,1).
- Fundo detectado vira um `<rect>` de página inteira no SVG; sem ele um
  fundo escuro com texto claro perderia o contraste.
- Paleta k-means++ determinística em OKLab, limitada por `colors`/preset;
  cor de cada camada é a média dos pixels originais.
- A paleta é calculada só nos pixels de miolo (erosão de raio 2 com
  tolerância de cor), não na franja de anti-aliasing; centros mais próximos
  que 0,04 em OKLab são fundidos. Sem isso, imagens com borda suave gastam
  as cores em tons intermediários e geram centenas de formas minúsculas.
- `remove_noise`: despeckle 3×3 (só pixels isolados), filtro de moda
  espacial com maioria de 2/3 **e** exigência de centro quase isolado (≤ 2
  vizinhos da própria cor), e absorção de regiões menores que 1/16384 da
  imagem pelo vizinho majoritário. A área da região é contada com **8
  vizinhos**: com 4, um traço de 1 px na diagonal vira dezenas de regiões de
  1 pixel e o traço inteiro era absorvido como ruído. Custo medido em
  `pexels-steve`: RMSE 23,1 → 22,1 e +28% de bytes (textura da pintura com
  mais manchas diagonais preservadas); nas fixtures, `star` foi de 4,09 para
  3,80 e `nodejs` de 4,17 para 4,12.
- Buracos: todos os subpaths de uma cor vão no mesmo `<path>` com
  `fill-rule="evenodd"`; paths separados não se anulariam.

### M3 — Qualidade de curva e otimização *(concluído na 1.0.0)*
- Douglas-Peucker para detectar cantos e reduzir vértices; o ajuste cúbico
  é feito **por mínimos quadrados (algoritmo de Schneider) sobre o contorno
  denso**, não interpolando os vértices. O erro máximo do ajuste é a própria
  `tolerance`; `smoothing` encurta as alças. Cantos só são preservados quando
  os dois lados são longos (degraus de escada têm lados curtos e são
  suavizados).
- O contorno denso passa por três suavizações binomiais antes do ajuste, com
  os extremos fixos. A escada de pixels oscila ±1 px em volta da borda real;
  ajustar direto nela deixa ondulações visíveis. O ajuste usa o contorno
  suavizado, mas **o erro é medido no contorno original**, então a curva não
  se afasta da borda. `scripts/quality_report.py` mede RMSE, bytes e nós
  antes e depois de cada mudança.
- `OptimizerPass`: quantização, remoção de segmentos/colineares, writer
  com `H`/`V` e grouping `<g fill>`, budgets golden no CI.
- Trechos quase circulares viram arcos SVG (`A`): o círculo é ajustado por
  Kåsa, os extremos são projetados na circunferência e o arco só entra se o
  resíduo for pequeno **e se os pontos realmente se afastarem da corda**
  (flecha medida nos pontos, não no círculo ajustado). Só o resíduo deixava
  uma aresta reta virar arco: qualquer reta cabe numa circunferência grande,
  e o arco resultante saía 1 px da borda. Isso remove facetas em curvas sem
  piorar o RMSE.
- Fronteiras entre camadas vizinhas: cada máscara cresce 1 px **sob** as
  camadas que são pintadas depois. A suavização independente dos dois lados
  deixava uma fresta clara de ~1 px entre as cores; a sobreposição a cobre
  sem mover a borda visível nem encolher detalhes finos (o fundo nunca é
  invadido). Em `two-discs` o RMSE caiu de 5,0 para 3,2 e o SVG de 741 para
  453 bytes. O teste `two_adjacent_colors_share_a_seam` (golden
  `two-colors`) fixa o comportamento: a camada de baixo chega a `H17` e a de
  cima começa em `16`.
- Um laço com um único canto é dividido no vértice mais distante. Sem isso o
  trecho daria a volta completa e um arco de 360° desenharia um path de dois
  pontos (nada).
- A simplificação devolve **índices** do contorno denso, não pontos. Num
  contorno que passa duas vezes pelo mesmo ponto (pinch), procurar o ponto
  por igualdade achava sempre a primeira ocorrência: os dois âncoras caíam
  na mesma posição e o laço era traçado duas vezes. Em `evenodd` o segundo
  passe anulava o primeiro e a forma sumia — no `pexels-steve` uma faixa de
  62×164 px virou 3 pixels. O teste
  `self_touching_ring_keeps_one_ordered_pass` fixa a ordem dos índices.

### M4 — Robustez de lib *(parcial)*
- `trace_pixels` e `RasterImage` públicos (feito).
- Faltam limites de entrada (dimensões/px máximos configuráveis), erros
  mais finos, `cargo deny` (licenças) e fuzz leve no decodificador.
- MSRV declarada (1.88, exigida pelo `image` 0.25).
- CLI: flags novas só se mapearem 1:1 às opções da lib.

### M5 — v1.0.0 *(publicada)*
Crates `mysvg` e `mysvg-cli` 1.0.0 no crates.io, com interface pública
congelada (mudanças só aditivas) e builds de Linux x64, Windows x64 e
Android aarch64. Faltam CHANGELOG e validação em macOS.

### Resultados negativos (testados e descartados)
- **Biarco (dois arcos por trecho)**: cortar o trecho no ponto mais
distante da corda e ajustar um arco em cada metade piora o RMSE e não
reduz bytes. Arcos com extremos fora da circunferência exigem emendas de
1 px, que criam bicos. O ajuste cúbico fica.
- **Converter cúbicas isoladas em arcos**: piora quinas (a estrela vai de
RMSE 4,1 para 8,8) e quase não muda o tamanho. Só o arco de trecho inteiro
compensa.
- **Pontas em cunha menores que 1 px** (fixture `spiral-wedge`): não são
  perdidas pelo ajuste de curva, e sim pela segmentação, que absorve as
  pontas finas. A fixture `spiral-stroke` cobre o caso realista de traço
  fino.
- **Sobreposição simétrica de 1 px** (todas as camadas invadindo todas): pior
  que a sobreposição só para baixo. A cor de baixo reaparece como listra de
  1 px sob a borda suavizada da de cima (`two-discs` vai a RMSE 6,4; `oip` a
  10,8).
- **Sobrepor só onde a emenda faz curva** (pular a franja em trechos retos,
  onde as duas curvas coincidem): o limite fica serrilhado, a camada de baixo
  ganha degraus e o path cresce — `two-discs` vai a RMSE 3,4, 664 bytes e 42
  nós (contra 3,2 / 453 / 33) e `oip` a 5,8 KB. A franja contínua fica.

### Pós-1.0 (planejado, não bloqueia)
`scripts/stress_check.py` cobre casos difíceis que não estão nas fixtures:
traço de 1 px (reto e diagonal), `pinch`, listras diagonais, grade fina,
buraco que toca a borda e forma encostada na borda. Roda fora do CI.
Mosaic seam-free; menos facetas nas curvas que não fecham círculo (biarcos);
watershed para fotos; paleta fixa via API/CLI; gradients; WASM bindings;
otimização de performance (paralelismo por camada).

## 5. Critérios de aceite da v1.0.0

- [ ] PNG/JPEG/WebP/BMP de entrada, P&B e cor, com e sem alfa.
- [ ] Presets `balanced/smooth/detail` + overrides por campo estáveis.
- [ ] Determinismo byte a byte; budgets de tamanho/nós nas goldens.
- [ ] Lib utilizável sem disco (`trace_pixels`) e sem `unsafe`.
- [ ] Erros tipados documentados; CLI com códigos de saída estáveis.
- [x] Build verde em Linux x64, Windows x64 e Android aarch64; MSRV
declarada; licença MIT mantida. (macOS não testado.)
- [ ] Zero dependência sem justificativa/licença checada.

## Referências

- Potrace: https://potrace.sourceforge.net/
- VTracer: https://github.com/visioncortex/vtracer (docs em `docs/design/`)
- `image`: https://github.com/image-rs/image
- `kurbo`: https://github.com/Linebender/kurbo
