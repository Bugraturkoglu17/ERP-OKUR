"""Turkish-aware casing for human-readable names and addresses."""

_TURKISH_I = str.maketrans({"i": "İ", "ı": "I"})


def upper_tr(value: str) -> str:
    return value.translate(_TURKISH_I).upper()


def normalize_phone(value: str) -> str:
    """Türkiye numarası başında 0/90 olmadan 10 hane saklanır (5551112233).

    10 haneye indirgenemeyen değer (ör. yabancı numara) olduğu gibi, boşlukları kırpılarak kalır.
    """
    raw = value.strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) > 10 and digits.startswith("90"):
        digits = digits[2:]
    digits = digits.lstrip("0")
    return digits if len(digits) == 10 else raw
