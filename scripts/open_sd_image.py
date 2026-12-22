"""Descifra y descomprime una imagen de la SD (lo usa sd-image.sh open). La clave no se muestra ni se guarda."""

import argparse
import getpass
import sys
import time
from pathlib import Path

import pyrage
import zstandard


class Progress:
    """Recibe lo descifrado, lo descomprime al vuelo y enseña por dónde va."""

    def __init__(self, f):
        self.f, self.last = f, 0.0
        self.d = zstandard.ZstdDecompressor().decompressobj()

    def write(self, data) -> int:
        self.f.write(self.d.decompress(bytes(data)))
        if time.monotonic() - self.last > 1:
            self.last = time.monotonic()
            print(f"\r  {self.f.tell() / 1e9:.1f} GB", end="", flush=True)
        return len(data)

    def flush(self) -> None:
        self.f.flush()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("image", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--key", type=Path)
    a = ap.parse_args()
    key = a.key.read_text() if a.key else getpass.getpass("Clave privada de las copias (no se muestra): ")
    try:
        identity = pyrage.x25519.Identity.from_str(key.strip())
    except pyrage.IdentityError:
        print("Eso no es una clave válida: es la línea que empieza por AGE-SECRET-KEY-", file=sys.stderr)
        return 1
    print("Descifrando (unos minutos)")
    part = a.out.with_suffix(".part")
    try:
        with open(a.image, "rb") as src, open(part, "wb") as dst:
            out = Progress(dst)
            pyrage.decrypt_io(src, out, [identity])
            if not out.d.eof:
                raise ValueError("la imagen está incompleta")
        part.replace(a.out)
    except (pyrage.DecryptError, zstandard.ZstdError, ValueError, OSError) as exc:
        print(f"\nNo se ha podido abrir ({exc}): la clave no es la de esta imagen, o el fichero está dañado", file=sys.stderr)
        return 1
    finally:
        part.unlink(missing_ok=True)      # sin cifrar: no dejar restos
    print(f"\r  {a.out.stat().st_size / 1e9:.1f} GB ✓")
    return 0


if __name__ == "__main__":
    sys.exit(main())
