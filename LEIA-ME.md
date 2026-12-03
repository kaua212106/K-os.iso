# KauãOS — kit para gerar a ISO (versão definitiva)

Gera uma ISO de Debian 12 Live que abre direto na interface do KauãOS, com instalador gráfico (Calamares).
A ISO não vem pronta: você gera pelo GitHub e copia o arquivo para o pendrive com Ventoy.

## Gerar a ISO pelo GitHub (sem Linux)
1. Crie um repositório e envie o conteúdo desta pasta, **incluindo a pasta `.github`** (oculta). Use um computador.
2. Aba **Actions** → **Gerar ISO do KauaOS** → **Run workflow**.
3. Em 30–60 min, baixe `KauaOS-ISO` em *Artifacts*, extraia o .zip e pegue o `KauaOS.iso`.
4. Copie o `KauaOS.iso` para o pendrive do Ventoy e dê boot por ele.

(Num Linux Debian/Ubuntu com ~10 GB livres: `sudo ./build.sh`.)

## O que é real na ISO (e simulado na versão web)
- **Terminal:** shell bash de verdade (programas interativos como nano/top não funcionam).
- **Arquivos e Notas:** leem e gravam os arquivos reais do pendrive/disco.
- **Navegador:** abre o Chromium de verdade em outra janela.
- **Rede (Wi-Fi), volume e Sensores (CPU, RAM, temperatura, disco):** dados e controles reais.
- **Instalar KOS:** abre o Calamares (apaga dados do disco escolhido — cuidado).
- Ainda simulados: scanner de portas do app Segurança.

## Segurança
O servidor local só atende 127.0.0.1, exige token aleatório gerado a cada boot e confere Host/Origin.

## Importante
- Teste primeiro numa máquina virtual (VirtualBox/QEMU) antes do PC real.
- Secure Boot: desative na BIOS ou aceite a chave do Ventoy no primeiro boot.
- O build completo da ISO ainda não foi executado; se o GitHub Actions falhar, mande o erro para ajuste.
  Pontos de maior risco: login automático após instalar e áudio em alguns notebooks.
