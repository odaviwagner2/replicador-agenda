"""Desenha o ícone do app (ui/icone.ico e ui/icone.png). Rode de novo se quiser recriar."""
import os
from PIL import Image, ImageDraw, ImageFilter

AQUI = os.path.dirname(os.path.abspath(__file__))
N = 1024  # desenha grande e reduz (fica liso)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


def desenhar():
    img = Image.new("RGBA", (N, N), (0, 0, 0, 0))

    # fundo: quadrado arredondado com degradê laranja (claro em cima, forte embaixo)
    grad = Image.new("RGBA", (N, N))
    gd = ImageDraw.Draw(grad)
    for y in range(N):
        gd.line([(0, y), (N, y)], fill=lerp((255, 146, 64, 255), (232, 70, 0, 255), y / N))
    mask = Image.new("L", (N, N), 0)
    m = 56
    ImageDraw.Draw(mask).rounded_rectangle([m, m, N - m, N - m], radius=210, fill=255)
    # sombra suave
    sombra = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ImageDraw.Draw(sombra).rounded_rectangle([m, m + 18, N - m, N - m + 18], radius=210, fill=(0, 0, 0, 110))
    img = Image.alpha_composite(img, sombra.filter(ImageFilter.GaussianBlur(18)))
    img.paste(grad, (0, 0), mask)
    # brilho em cima
    brilho = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    ImageDraw.Draw(brilho).ellipse([-200, -620, N + 200, 420], fill=(255, 255, 255, 38))
    brilho.putalpha(Image.composite(brilho.getchannel("A"), Image.new("L", (N, N), 0), mask))
    img = Image.alpha_composite(img, brilho)

    d = ImageDraw.Draw(img)
    branco = (255, 255, 255, 255)
    # calendário
    x0, y0, x1, y1 = 232, 268, 792, 812
    d.rounded_rectangle([x0, y0, x1, y1], radius=78, fill=branco)
    # faixa de cima do calendário (laranja escuro translúcido sobre o branco)
    topo = Image.new("RGBA", (N, N), (0, 0, 0, 0))
    td = ImageDraw.Draw(topo)
    td.rounded_rectangle([x0, y0, x1, y1], radius=78, fill=(40, 18, 8, 255))
    corte = Image.new("L", (N, N), 0)
    ImageDraw.Draw(corte).rectangle([0, 0, N, 410], fill=255)
    topo.putalpha(Image.composite(topo.getchannel("A"), Image.new("L", (N, N), 0), corte))
    img = Image.alpha_composite(img, topo)
    d = ImageDraw.Draw(img)
    # argolas
    for cx in (382, 642):
        d.rounded_rectangle([cx - 30, 196, cx + 30, 336], radius=30, fill=branco)
        d.rounded_rectangle([cx - 14, 212, cx + 14, 320], radius=14, fill=(255, 120, 40, 255))
    # cruz (o "+" da Crer+Ser) no meio da folha
    cor = (240, 84, 6, 255)
    cx, cy, braco, esp = 512, 612, 140, 64
    d.rounded_rectangle([cx - esp // 2, cy - braco - 20, cx + esp // 2, cy + braco + 20], radius=18, fill=cor)
    d.rounded_rectangle([cx - braco, cy - esp // 2 - 30, cx + braco, cy + esp // 2 - 30], radius=18, fill=cor)
    return img


def main():
    img = desenhar()
    img.resize((512, 512), Image.LANCZOS).save(os.path.join(AQUI, "ui", "icone.png"))
    img.save(os.path.join(AQUI, "ui", "icone.ico"),
             sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("ok")


if __name__ == "__main__":
    main()
