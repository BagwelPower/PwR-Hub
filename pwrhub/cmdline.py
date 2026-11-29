"""Windows komut satırlarını ayrıştırma ve kurma.

GOG gibi başlatıcılar oyunu tek bir komut satırı olarak kaydeder:
    "C:\\GOG Games\\Oyun\\DOSBOX\\DOSBox.exe" -conf "..\\oyun.conf" -noconsole
Bunu çalıştırılacak dosya ve bağımsız değişkenler olarak ayırırız.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys


def split_command(command: str, exists=os.path.isfile) -> tuple[str, str]:
    """'"C:\\a b\\oyun.exe" -x' -> ('C:\\a b\\oyun.exe', '-x').

    Tırnaksız komutlarda klasör adında da ".exe" geçebilir ("Site.com
    Collection\\..."): olası bölme noktalarından diskte gerçekten bulunan en
    uzun dosya seçilir; hiçbiri bulunamazsa ilk aday kullanılır.
    """
    command = command.strip()
    if not command:
        return "", ""
    if command.startswith('"'):
        end = command.find('"', 1)
        if end == -1:
            return command.strip('"'), ""
        return command[1:end], command[end + 1:].strip()
    # Tırnaksız: yol çalıştırılabilir bir uzantıyla biter (yolda boşluk olabilir).
    ends = [m.end() for m in re.finditer(r"\.(?:exe|bat|cmd|com)(?=\s|$)", command, re.IGNORECASE)]
    if ends:
        chosen = next((end for end in reversed(ends) if exists(command[:end])), ends[0])
        return command[:chosen], command[chosen:].strip()
    first, _, rest = command.partition(" ")
    return first, rest.strip()


def build_args(exe: str, args: str) -> list[str] | str:
    """Popen'a verilecek komut.

    Windows'ta bağımsız değişkenler olduğu gibi (tek metin) iletilir; oyunlar
    kendi ayrıştırma kurallarını kullandığı için bölmek bozabilir.
    """
    if not args.strip():
        return [exe]
    if sys.platform == "win32":
        return f"{subprocess.list2cmdline([exe])} {args.strip()}"
    try:
        return [exe, *shlex.split(args)]
    except ValueError:   # kapanmamış tırnak: boşluklardan böl
        return [exe, *args.split()]
