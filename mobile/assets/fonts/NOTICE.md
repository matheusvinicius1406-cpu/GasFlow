# Fontes do GasFlow Driver (Sora + Inter)

Os arquivos em `mobile/android/app/src/main/assets/fonts/` são as fontes do
design system. O React Native Android resolve a família pelo **nome do
arquivo**, e procura `<família>_bold` quando o peso é ≥ 700 — por isso cada
família tem dois arquivos:

| Arquivo | Família em `fonts` | Peso | Origem |
| --- | --- | --- | --- |
| `Sora_regular.ttf` | `Sora` | 400 | Google Fonts — `ofl/sora` |
| `Sora_bold.ttf` | `Sora` | 700 | Google Fonts — `ofl/sora` |
| `Inter_regular.ttf` | `Inter` | 400 | Google Fonts — `ofl/inter` |
| `Inter_bold.ttf` | `Inter` | 700 | Google Fonts — `ofl/inter` |

As instâncias estáticas foram extraídas das fontes variáveis do repositório
`google/fonts` com:

```bash
python -m fontTools.varLib.instancer "Sora[wght].ttf" wght=400 -o Sora_regular.ttf
python -m fontTools.varLib.instancer "Sora[wght].ttf" wght=700 -o Sora_bold.ttf
python -m fontTools.varLib.instancer "Inter[opsz,wght].ttf" wght=400 opsz=16 -o Inter_regular.ttf
python -m fontTools.varLib.instancer "Inter[opsz,wght].ttf" wght=700 opsz=16 -o Inter_bold.ttf
```

Licença: ambas são **SIL Open Font License 1.1**
(<https://openfontlicense.org>). O release deve distribuir o `OFL.txt` de cada
fonte junto das notas da versão. Sem os arquivos no build, o Android usa a
fonte do sistema — nenhuma tela deixa de renderizar.
