"""A fixed set of questions with answers that can be checked automatically.
No AI judge: every check is a rule, so scores are repeatable and anyone can audit them."""
from __future__ import annotations

import json
import re

# (id, category, question, check, expected)
QUESTIONS = [
    ("mult", "math", "What is 17 multiplied by 23? Reply with just the number.", "number", 391),
    ("add", "math", "What is 1234 + 5678? Reply with just the number.", "number", 6912),
    ("pct", "math", "A jacket costs $40 and is 25% off. What is the sale price in dollars? Reply with just the number.", "number", 30),
    ("pow", "math", "What is 2 to the power of 10? Reply with just the number.", "number", 1024),
    ("sqrt", "math", "What is the square root of 144? Reply with just the number.", "number", 12),
    ("km", "math", "Convert 3.5 kilometers to meters. Reply with just the number.", "number", 3500),
    ("compare", "reasoning", "Which number is larger, 9.11 or 9.9? Reply with just the number.", "number", 9.9),
    ("time", "reasoning", "A train leaves at 14:40 and the trip takes 2 hours 35 minutes. What time does it arrive? Reply in HH:MM format only.", "regex", r"\b17:15\b"),
    ("youngest", "reasoning", "Alice is older than Bob. Bob is older than Carol. Who is the youngest? Reply with one word.", "word", "carol"),
    ("prime", "reasoning", "Is 97 a prime number? Reply with yes or no.", "word", "yes"),
    ("letters", "reasoning", "How many times does the letter r appear in the word strawberry? Reply with just the number.", "number", 3),
    ("leap", "facts", "How many days are in a leap year? Reply with just the number.", "number", 366),
    ("capital", "facts", "What is the capital city of Australia? Reply with one word.", "word", "canberra"),
    ("gold", "facts", "What is the chemical symbol for gold? Reply with the symbol only.", "word", "au"),
    ("hexagon", "facts", "How many sides does a hexagon have? Reply with just the number.", "number", 6),
    ("spanish", "facts", "Translate 'thank you' into Spanish. Reply with the translation only.", "word", "gracias"),
    ("py_len", "code", "What does this Python code print?\nprint(len('hello world'))\nReply with the output only.", "number", 11),
    ("py_sum", "code", "What does this Python code print?\nprint(sum(range(5)))\nReply with the output only.", "number", 10),
    ("py_list", "code", "What does this Python code print?\nprint(sorted([3, 1, 2])[::-1])\nReply with the output only.", "regex", r"\[\s*3\s*,\s*2\s*,\s*1\s*\]"),
    ("json", "instructions", "Turn this into JSON with the keys \"name\" and \"age\": Maria is 34 years old. Reply with the JSON only.", "json", {"name": "Maria", "age": 34}),
    ("email", "instructions", "Extract the email address from this text: 'Questions? Write to help@example.org any time.' Reply with the email only.", "exact", "help@example.org"),
    ("upper", "instructions", "Write the word banana in all capital letters and nothing else.", "exact", "BANANA"),
    ("sort", "instructions", "Sort these numbers from smallest to largest, separated by commas: 42, 7, 19, 3", "regex", r"^\s*3\s*,\s*7\s*,\s*19\s*,\s*42\s*\.?\s*$"),
    ("three", "instructions", "Describe the sky in exactly three words. Reply with the three words only.", "wordcount", 3),
    ("short", "instructions", "Rewrite as one sentence of fewer than 12 words: 'The meeting has been moved. It will now be held on Friday.' Reply with the sentence only.", "short_friday", 12),
]

CATEGORIES = ["math", "reasoning", "facts", "code", "instructions"]
_NUM = re.compile(r"-?\d+(?:,\d{3})*(?:\.\d+)?")


def _clean(text: str) -> str:
    return text.strip().strip("`").strip()


def grade(check: str, expected, answer: str) -> bool:
    a = _clean(answer)
    low = a.lower()
    if check == "number":
        nums = [float(n.replace(",", "")) for n in _NUM.findall(a)]
        # The answer should lead with the number (lets "391." or "391 (17 x 23)" pass, not a list of guesses)
        return bool(nums) and abs(nums[0] - float(expected)) < 1e-6 if len(nums) <= 3 else False
    if check == "word":
        first = re.findall(r"[a-zA-Z]+", low)
        return bool(first) and first[0] == expected
    if check == "exact":
        return a.strip(" .\"'") == expected
    if check == "regex":
        return re.search(expected, a) is not None
    if check == "json":
        m = re.search(r"\{[\s\S]*\}", a)
        if not m:
            return False
        try:
            obj = json.loads(m.group(0))
        except ValueError:
            return False
        return str(obj.get("name", "")).strip() == expected["name"] and str(obj.get("age", "")).strip() == str(expected["age"])
    if check == "wordcount":
        return len(re.findall(r"[A-Za-z][A-Za-z'-]*", a)) == expected and "\n" not in a
    if check == "short_friday":
        words = re.findall(r"[A-Za-z0-9']+", a)
        return 0 < len(words) < expected and "friday" in low and a.count(".") <= 1
    raise ValueError(f"unknown check {check}")


def messages(question: str) -> list[dict]:
    return [{"role": "system", "content": "Answer exactly as instructed. Do not explain."}, {"role": "user", "content": question}]
