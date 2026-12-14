"""Extract local numeric candidates and apply a device's numeric limits."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_FLOOR, Decimal
from math import isfinite
import re
from typing import Literal
import unicodedata

type NumericUnit = Literal[
    "percent", "degrees", "celsius", "fahrenheit", "kelvin",
    "seconds", "minutes", "hours",
]

_DIGITS = re.compile(r"[+−-]?[0-9]+(?:[.,][0-9]+)?\Z")
_SHORT_DIGITS = re.compile(r"[0-9]{1,3}\Z")
_KELVIN_GROUPED_DIGITS = re.compile(r"[+−-]?[1-9][0-9]{0,2}(?:\.[0-9]{3})+\Z")
_TOKEN = re.compile(
    r"(?<![\w+−-])[+−-]?(?>[0-9]+(?:[.,][0-9]+)*)(?=$|[^\w]|"
    r"(?i:c|f|k|kelvins?|s|sec|seg|min|h|hr|hrs|minutos?|minutes?|"
    r"segundos?|seconds?|horas?|hours?)(?!\w))"
    r"|[^\W\d_]+|°[cfkCFK]?|[^\s\d]"
)
_ALTERNATIVE = re.compile(r"\s*(?:ou|or)\s*", re.IGNORECASE)
_DURATION_JOIN = re.compile(r"\s*(?:e|and|,)?\s*", re.IGNORECASE)
_DURATION_SCALES = {"seconds": 1, "minutes": 60, "hours": 3600}
_ONES = {
    "zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2,
    "tres": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7,
    "oito": 8, "nove": 9,
}
_TEENS = {
    "dez": 10, "onze": 11, "doze": 12, "treze": 13, "catorze": 14,
    "quatorze": 14, "quinze": 15, "dezesseis": 16, "dezasseis": 16,
    "dezessete": 17, "dezassete": 17, "dezoito": 18, "dezenove": 19,
    "dezanove": 19,
}
_TENS = {
    "vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50,
    "sessenta": 60, "setenta": 70, "oitenta": 80, "noventa": 90,
}
_HUNDREDS = {
    "cem": 100, "cento": 100, "duzentos": 200, "duzentas": 200,
    "trezentos": 300, "trezentas": 300, "quatrocentos": 400,
    "quatrocentas": 400, "quinhentos": 500, "quinhentas": 500,
    "seiscentos": 600, "seiscentas": 600, "setecentos": 700,
    "setecentas": 700, "oitocentos": 800, "oitocentas": 800,
    "novecentos": 900, "novecentas": 900,
}
_DECIMAL_WORDS = frozenset(("virgula", "ponto"))
_HALF_WORDS = frozenset(("meio", "meia"))
_ABSOLUTE_WORDS = frozenset(("para", "pra", "ate", "to"))
_RELATIVE_WORDS = frozenset((
    "aumenta", "aumentar", "aumente", "abaixa", "abaixar", "abaixe",
    "baixa", "baixar", "baixe", "diminui", "diminuir", "diminua",
    "reduz", "reduzir", "reduza", "sobe", "subir", "suba",
    "desce", "descer", "desca", "increase", "decrease", "raise", "lower",
))
_UNIT_WORDS: dict[str, NumericUnit] = {
    "%": "percent", "percent": "percent", "porcento": "percent",
    "°": "degrees", "grau": "degrees", "graus": "degrees",
    "degree": "degrees", "degrees": "degrees",
    "°c": "celsius", "c": "celsius", "celsius": "celsius",
    "°f": "fahrenheit", "f": "fahrenheit", "fahrenheit": "fahrenheit",
    "°k": "kelvin", "k": "kelvin", "kelvin": "kelvin", "kelvins": "kelvin",
    "s": "seconds", "sec": "seconds", "seg": "seconds",
    "second": "seconds", "seconds": "seconds", "segundo": "seconds", "segundos": "seconds",
    "min": "minutes", "minute": "minutes", "minutes": "minutes",
    "minuto": "minutes", "minutos": "minutes",
    "h": "hours", "hr": "hours", "hrs": "hours", "hour": "hours", "hours": "hours",
    "hora": "hours", "horas": "hours",
}
_TEMPERATURE_SCALES: dict[str, NumericUnit] = {
    "c": "celsius", "celsius": "celsius",
    "f": "fahrenheit", "fahrenheit": "fahrenheit",
    "k": "kelvin", "kelvin": "kelvin", "kelvins": "kelvin",
}


@dataclass(frozen=True, slots=True)
class NumericCandidate:
    """A value from the request, keeping the original spelling and position."""

    id: str
    value: float
    unit: NumericUnit | None
    text: str
    start: int
    end: int
    relative: bool | None


@dataclass(frozen=True, slots=True)
class _Token:
    key: str
    start: int
    end: int


def _normalized(text: str) -> str:
    return "".join(
        char for char in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(char)
    )


def _tokenize(text: str) -> tuple[_Token, ...]:
    return tuple(
        _Token(_normalized(m[0]), m.start(), m.end()) for m in _TOKEN.finditer(text)
    )


def _word(tokens: Sequence[_Token], position: int) -> str:
    return tokens[position].key if 0 <= position < len(tokens) else ""


def _below_hundred(tokens: Sequence[_Token], position: int) -> tuple[int, int] | None:
    key = _word(tokens, position)
    if key in _ONES:
        return _ONES[key], position + 1
    if key in _TEENS:
        return _TEENS[key], position + 1
    if key not in _TENS:
        return None
    value = _TENS[key]
    if _word(tokens, position + 1) == "e" and (
        one := _ONES.get(_word(tokens, position + 2))
    ):
        return value + one, position + 3
    return value, position + 1


def _below_thousand(tokens: Sequence[_Token], position: int) -> tuple[int, int] | None:
    key = _word(tokens, position)
    if key not in _HUNDREDS:
        return _below_hundred(tokens, position)
    end = position + 1
    value = _HUNDREDS[key]
    if key != "cem" and _word(tokens, end) == "e" and (
        remainder := _below_hundred(tokens, end + 1)
    ) is not None:
        return value + remainder[0], remainder[1]
    return value, end


def _integer_words(tokens: Sequence[_Token], position: int) -> tuple[int, int] | None:
    number = _below_thousand(tokens, position)
    key = _word(tokens, position)
    if _SHORT_DIGITS.fullmatch(key) and _word(tokens, position + 1) == "mil":
        return _thousands_with_remainder(tokens, position + 2, int(key))
    prefix, end = number if number is not None else (1, position)
    if _word(tokens, end) != "mil":
        return number
    return _thousands_with_remainder(tokens, end + 1, prefix)


def _thousands_with_remainder(
    tokens: Sequence[_Token], position: int, prefix: int,
) -> tuple[int, int]:
    start = position + (_word(tokens, position) == "e")
    key = _word(tokens, start)
    if _SHORT_DIGITS.fullmatch(key):
        return prefix * 1000 + int(key), start + 1
    if (remainder := _below_thousand(tokens, start)) is not None:
        return prefix * 1000 + remainder[0], remainder[1]
    return prefix * 1000, position


def _fraction_words(tokens: Sequence[_Token], position: int) -> tuple[str, int] | None:
    # Read digit-by-digit decimals, preserving explicitly spoken leading zeroes.
    digits = []
    end = position
    while True:
        token = _word(tokens, end)
        if token in _ONES:
            digits.append(str(_ONES[token]))
        elif re.fullmatch(r"[0-9]+", token):
            digits.append(token)
        else:
            break
        end += 1
    if len(digits) > 1:
        return "".join(digits), end
    if (number := _integer_words(tokens, position)) is not None:
        return str(number[0]), number[1]
    if digits:
        return digits[0], end
    return None


def _read_unit(tokens: Sequence[_Token], position: int) -> tuple[NumericUnit | None, int]:
    key = _word(tokens, position)
    if key == "por" and _word(tokens, position + 1) == "cento":
        return "percent", position + 2
    if key in ("ponto", "pontos") and _word(tokens, position + 1) in (
        "percentual", "percentuais",
    ):
        return "percent", position + 2
    unit = _UNIT_WORDS.get(key)
    if unit == "degrees" and (
        scale := _TEMPERATURE_SCALES.get(_word(tokens, position + 1))
    ) is not None:
        return scale, position + 2
    return (unit, position + 1) if unit else (None, position)


def _numeric_mode(tokens: Sequence[_Token], start: int) -> bool | None:
    previous = _word(tokens, start - 1)
    if previous in _ABSOLUTE_WORDS or (
        previous in ("os", "as", "o", "a") and _word(tokens, start - 2) in _ABSOLUTE_WORDS
    ):
        return False
    if previous == "mais":
        return True
    for token in reversed(tokens[max(0, start - 8):start]):
        if token.key in (",", ".", "!", "?", ";"):
            break
        if token.key in _ABSOLUTE_WORDS:
            return False
        if token.key in _RELATIVE_WORDS:
            return True
    return None


def _read_candidate(
    tokens: Sequence[_Token], start: int,
) -> tuple[float, NumericUnit | None, int] | None:
    key = _word(tokens, start)
    number_start = start + (key == "menos")
    digits = _word(tokens, number_start)
    negative = key == "menos" or digits.startswith(("-", "−"))
    grouped_kelvin = (
        _KELVIN_GROUPED_DIGITS.fullmatch(digits)
        and _read_unit(tokens, number_start + 1)[0] == "kelvin"
    )
    if _DIGITS.fullmatch(digits) or grouped_kelvin:
        unsigned = digits.lstrip("+−-")
        end = number_start + 1
        if _SHORT_DIGITS.fullmatch(unsigned) and _word(tokens, end) == "mil":
            amount, end = _thousands_with_remainder(tokens, end + 1, int(unsigned))
            value = float(amount)
        else:
            normalized = unsigned.replace(".", "") if grouped_kelvin else unsigned
            value = float(normalized.replace(",", "."))
        if negative:
            value = -value
        if not isfinite(value):
            return None
    elif _word(tokens, number_start) in _HALF_WORDS:
        unit, end = _read_unit(tokens, number_start + 1)
        return (-0.5 if negative else 0.5, unit, end) if unit is not None else None
    else:
        if key == "cento" and _word(tokens, start - 1) == "por":
            return None
        if (number := _integer_words(tokens, number_start)) is None:
            return None
        value = float(-number[0] if negative else number[0])
        end = number[1]
    if _word(tokens, end) in _DECIMAL_WORDS and (
        fraction := _fraction_words(tokens, end + 1)
    ) is not None:
        magnitude = float("0." + fraction[0])
        value += -magnitude if negative else magnitude
        end = fraction[1]
    if _word(tokens, end) == "e" and _word(tokens, end + 1) in _HALF_WORDS:
        value += -0.5 if negative else 0.5
        end += 2
    unit, with_unit = _read_unit(tokens, end)
    if unit and _word(tokens, with_unit) == "e" and _word(tokens, with_unit + 1) in _HALF_WORDS:
        value += -0.5 if negative else 0.5
        with_unit += 2
    if key in ("um", "uma") and end == start + 1 and unit is None:
        next_word = _word(tokens, end)
        if next_word and next_word not in ("?", ".", "!", ",", "ou", "or"):
            return None  # The article in “uma cortina” is not a numeric value.
    return value, unit, with_unit


def _entity_tokens(tokens: Sequence[_Token]) -> tuple[_Token, ...]:
    canonical = []
    position = 0
    while position < len(tokens):
        token = tokens[position]
        if (number := _integer_words(tokens, position)) is not None:
            value, end = number
            canonical.append(_Token(str(value), token.start, tokens[end - 1].end))
            position = end
        else:
            canonical.append(token)
            position += 1
    return tuple(canonical)


def _entity_spans(
    tokens: Sequence[_Token], entity_names: Iterable[str],
) -> tuple[tuple[int, int], ...]:
    """Find spelled or digit forms of numbers in named targets, such as cortina 2."""
    canonical = _entity_tokens(tokens)
    words = tuple(token.key for token in canonical)
    spans = []
    for name in entity_names:
        pattern = tuple(token.key for token in _entity_tokens(_tokenize(name)))
        if not any(_DIGITS.fullmatch(key) for key in pattern) or not any(
            key.isalpha() for key in pattern
        ):
            continue
        for start in range(len(words) - len(pattern) + 1):
            end = start + len(pattern)
            if words[start:end] == pattern:
                spans.append((canonical[start].start, canonical[end - 1].end))
    return tuple(spans)


def _merge_durations(
    candidates: Sequence[NumericCandidate], text: str,
) -> tuple[list[NumericCandidate], set[int]]:
    """Combine adjacent descending time units without merging alternatives."""
    merged: list[NumericCandidate] = []
    composite_starts: set[int] = set()
    index = 0
    while index < len(candidates):
        first = last = candidates[index]
        index += 1
        scale = _DURATION_SCALES.get(first.unit, 0)
        if not scale:
            merged.append(first)
            continue
        seconds = abs(Decimal(str(first.value))) * scale
        while index < len(candidates):
            following = candidates[index]
            next_scale = _DURATION_SCALES.get(following.unit, 0)
            between = text[last.end:following.start]
            if (
                not 0 < next_scale < scale or following.value < 0
                or not _DURATION_JOIN.fullmatch(between)
            ):
                break
            seconds += Decimal(str(following.value)) * next_scale
            last, scale = following, next_scale
            index += 1
        if first is last:
            merged.append(first)
        else:
            amount = float(-seconds if first.value < 0 else seconds)
            if not isfinite(amount):
                continue
            composite_starts.add(first.start)
            merged.append(replace(
                first, value=amount, unit="seconds",
                text=text[first.start:last.end], end=last.end,
            ))
    return merged, composite_starts


def extract_numeric_candidates(
    text: str, *, entity_names: Iterable[str] = (),
) -> tuple[NumericCandidate, ...]:
    """Identify numeric choices without selecting between alternatives."""
    tokens = _tokenize(text)
    spans = _entity_spans(tokens, entity_names)
    candidates: list[NumericCandidate] = []
    index = 0
    while index < len(tokens):
        if (number := _read_candidate(tokens, index)) is None:
            index += 1
            continue
        value, unit, end = number
        start_at, end_at = tokens[index].start, tokens[end - 1].end
        if not any(left < end_at and start_at < right for left, right in spans):
            candidates.append(NumericCandidate(
                f"valor_{len(candidates) + 1}", value, unit,
                text[start_at:end_at], start_at, end_at, _numeric_mode(tokens, index),
            ))
        index = end

    candidates, composite_starts = _merge_durations(candidates, text)
    # A simple alternative can omit its unit if its neighbour carries it.
    for indices in (range(len(candidates) - 1), range(len(candidates) - 2, -1, -1)):
        for index in indices:
            first, second = candidates[index:index + 2]
            if not _ALTERNATIVE.fullmatch(text[first.end:second.start]):
                continue
            if first.unit is None and second.unit is not None and second.start not in composite_starts:
                candidates[index] = replace(first, unit=second.unit)
            elif second.unit is None and first.unit is not None and first.start not in composite_starts:
                candidates[index + 1] = replace(second, unit=first.unit)
    return tuple(
        replace(candidate, id=f"valor_{position}")
        for position, candidate in enumerate(candidates, 1)
    )


def validate_numeric_value(value: float, minimum: float, maximum: float | None) -> float:
    """Reject non-finite, out-of-range, or inverted numeric limits."""
    if isinstance(minimum, bool) or not isfinite(minimum) or (
        maximum is not None
        and (isinstance(maximum, bool) or not isfinite(maximum) or maximum < minimum)
    ):
        raise ValueError("Invalid numeric limits")
    if isinstance(value, bool) or not isfinite(value) or value < minimum or (
        maximum is not None and value > maximum
    ):
        raise ValueError("Value outside the allowed numeric range")
    return float(value)


def quantize_numeric_value(
    value: float,
    step: float,
    *,
    minimum: float = 0.0,
    maximum: float | None = None,
    ties_up: bool = False,
) -> float:
    """Round a valid value to the nearest available step relative to the minimum."""
    validate_numeric_value(value, minimum, maximum)
    if isinstance(step, bool) or not isfinite(step) or step <= 0:
        raise ValueError("Invalid numeric step")
    lowest = Decimal(str(minimum))
    interval = Decimal(str(step))
    requested = Decimal(str(value))
    intervals = ((requested - lowest) / interval).to_integral_value(rounding=ROUND_FLOOR)
    lower = lowest + intervals * interval
    upper = lower + interval
    if maximum is not None and upper > Decimal(str(maximum)):
        return float(lower)
    midpoint = (lower + upper) / 2
    return float(upper if requested > midpoint or (ties_up and requested == midpoint) else lower)
