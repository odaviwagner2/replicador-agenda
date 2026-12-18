# Replicador de Agenda

Aplicativo da equipe de mídia da Igreja Crer+Ser: cola a agenda de cultos do mês e gera uma arte por culto a partir dos templates em PSD — **sem precisar do Photoshop**.

## Instalar

Baixe **Instalar.Replicador.de.Agenda.exe** na [última versão](../../releases/latest) e rode. Não precisa de administrador.
O app se atualiza sozinho: toda vez que abre, procura uma versão nova aqui no GitHub.

Templates, fotos, unidades e endereços ficam na pasta da equipe no OneDrive da igreja (`Replicador de Agenda\Equipe`);
artes e agendas ficam em `Documentos\Sistema Agenda` de cada PC.

## O que ele faz

- Lê a agenda colada e monta um culto por linha (data, horário, pregador, unidade, observações).
- Troca textos e fotos dos templates PSD (`motor.py`, com psd-tools) usando as fontes guardadas junto com cada template.
- Recorta o fundo das fotos dos pregadores (`recorte.py`, rembg).
- Equipe automática: Criação, Gerente de Design (rostos do mesmo tamanho, nada em cima de texto) e Revisão que mede a arte pronta.
- Aba Formatos: recria um PSD em outros tamanhos (feed, quadrado, telão).

## Desenvolver

```powershell
py -3.12 -m venv app\.venv
app\.venv\Scripts\python.exe -m pip install -r requirements.txt
app\.venv\Scripts\python.exe app\main.py
```

## Publicar uma versão

1. Suba o número em `app\VERSAO`.
2. Se mudou alguma biblioteca: suba `RUNTIME` em `app\runtime_info.py` e `instalador\launcher.py`, depois gere a base e o instalador:
   ```powershell
   app\.venv\Scripts\python.exe -m PyInstaller instalador\replicador.spec --noconfirm --distpath instalador\dist
   app\.venv\Scripts\python.exe instalador\publicar.py montar
   & "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" instalador\replicador.iss
   ```
3. Publique (cria a release no GitHub e copia para o OneDrive):
   ```powershell
   app\.venv\Scripts\python.exe instalador\publicar.py publicar "o que mudou"
   ```
