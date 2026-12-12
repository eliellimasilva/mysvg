# mysvg

Projeto multiplataforma com foco em vetorização de imagens raster em SVG.

> **Status:** v1.0.0 publicada no crates.io (`mysvg` e `mysvg-cli`). O
> pipeline funciona ponta a ponta com cor: PNG/JPEG/WebP/BMP → paleta em
> OKLab → camadas → contornos → curvas e arcos → SVG agrupado por cor. A
> API pública segue mudanças só aditivas, e a mesma entrada gera o mesmo
> SVG byte a byte.

## Objetivo

O `mysvg` converte imagens rasterizadas em gráficos vetoriais (SVG), com
uma experiência consistente entre diferentes plataformas.

## Instalação

```bash
cargo install mysvg-cli
```

## Arquitetura

O projeto é um **workspace Rust** com dois crates separados de propósito:

```text
crates/
├── mysvg/        Biblioteca: API pública de vetorização, reutilizável por qualquer projeto
└── mysvg-cli/    Binário `mysvg`: apenas a interface de linha de comando
```

| Crate | Papel | Quem depende dele |
|---|---|---|
| `mysvg` | Biblioteca (sem CLI, sem leitura de terminal/ambiente) | Outros projetos, apps desktop/web, serviços, ferramentas |
| `mysvg-cli` | Binário `mysvg` — traduz argumentos → opções → biblioteca → arquivo/stdout | Usuários de terminal |

A separação é a decisão central do projeto: **a biblioteca não sabe que o
CLI existe**. O CLI é um consumidor dela, como qualquer outro projeto pode
ser.

## Uso da biblioteca

```rust
use mysvg::{trace, VectorizeOptions};

let options = VectorizeOptions::default();
let svg = trace(std::path::Path::new("entrada.png"), &options)?;
println!("{}", svg.as_str());
```

Quem já decodificou a imagem (apps desktop/web, serviços) usa
`trace_pixels`, sem tocar em disco:

```rust
use mysvg::{trace_pixels, RasterImage, VectorizeOptions};

let image = RasterImage::from_rgba8(width, height, &rgba_bytes)?;
let svg = trace_pixels(&image, &VectorizeOptions::default())?;
```

Erros são valores retornados (`mysvg::Error`): a biblioteca nunca imprime,
nunca sai do processo e nunca lê variáveis de ambiente — cabe ao consumidor
decidir como exibir o problema.

A decodificação de arquivos vem da feature `raster`, ligada por padrão
(PNG/JPEG/WebP/BMP). Quem já tem os pixels em mãos pode compilar com
`default-features = false` e usar `trace_pixels` sem depender do crate
`image`.

## Uso pelo CLI

```bash
# entrada.png -> entrada.svg
mysvg entrada.png

# Opções úteis
mysvg -p smooth -c 16 -o saida.svg foto.png
mysvg --stdout logo.png > logo.svg
mysvg -v scan.png
```

O resultado é determinístico: a mesma entrada com as mesmas opções gera
exatamente o mesmo SVG. A paleta é quantizada em OKLab (16 cores no preset
`balanced`, 8 no `smooth`, 32 no `detail`; ajustável com `--colors`) e cada
região vira um path preenchido com sua cor média. Em imagens opacas, o
fundo dominante é pintado como um `<rect>` (senão um fundo escuro com texto
claro ficaria invisível) e buracos usam `fill-rule="evenodd"` no mesmo
path da forma. Trechos circulares viram arcos SVG (`A`), o que evita
facetas em curvas. Ruído de JPEG/AA é filtrado antes da segmentação, e
regiões pequenas são absorvidas pelo vizinho.

A especificação completa do CLI (sinopse, presets, exemplos e códigos de
saída) está em [`docs/CLI.md`](docs/CLI.md). O desenho do pipeline e os
marcos do projeto estão em [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Estrutura do repositório

```text
.
├── Cargo.toml            Workspace (membros: mysvg + mysvg-cli)
├── crates/
│   ├── mysvg/            Biblioteca pública
│   └── mysvg-cli/        Binário `mysvg`
├── docs/
│   ├── CLI.md            Especificação do CLI
│   └── ARCHITECTURE.md   Pipeline e marcos do projeto
└── .github/workflows/    Build multiplataforma (Linux x64, Windows x64, Android aarch64)
```

## Contribuições

Sugestões, relatos de problemas e contribuições são bem-vindos. Abra uma
issue para discutir uma ideia ou relatar um problema antes de iniciar uma
mudança maior.

## Licença

Distribuído sob a licença MIT. Consulte o arquivo [LICENSE](LICENSE) para
ver o texto completo.
