# KauãOS — kit da ISO (v2)

Gera uma ISO Debian 12 Live que abre direto no KauãOS (`index.html`), com instalador Calamares.
O build roda dentro de um container Debian 12 no GitHub Actions (o erro anterior vinha do Ubuntu do runner).

## Gerar
1. No repositório, deixe estes arquivos na raiz: `index.html`, `entrada.html`, `kauaos-helper.py`, `build.sh`, `.github/workflows/iso.yml` (e `teste-iso.yml` para testar).
2. **Actions** → **Gerar ISO do KauaOS** → **Run workflow**. Leva ~30–60 min.
3. Baixe `KauaOS-ISO` em *Artifacts*, extraia o .zip e copie `KauaOS.iso` para o pendrive do Ventoy.

Para mudar o sistema, edite só o `index.html`; o resto do kit não precisa mudar.

## Notas
- Teste numa máquina virtual antes do PC real. Secure Boot: desative ou aceite a chave do Ventoy.
- O instalador (Calamares) apaga dados do disco escolhido.
- Terminal, Arquivos, Rede, volume e Sensores são reais só dentro da ISO; na versão web são simulados.

## Modo persistente (criptografado)
- Ao ligar, aparece uma tela de entrada: **Entrar normalmente** (nada é salvo) ou **Modo persistente**.
- Na primeira vez, o modo persistente cria um arquivo criptografado (LUKS) no pendrive, na partição de dados do Ventoy,
  com login, senha, tamanho e opções do que salvar: documentos, configurações do KauãOS e redes Wi-Fi.
- Nas próximas vezes, basta login e senha. Sem a senha, o conteúdo não é legível.
- Exige pendrive com Ventoy e espaço livre (2 GB ou mais). Se não houver, o KauãOS entra direto no modo normal.
- **Atenção:** se esquecer a senha, os dados não têm recuperação. Faça cópia do que for importante.
