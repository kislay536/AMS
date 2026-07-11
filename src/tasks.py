"""Task set. Mock sequences have learnable structure (for Markov) and tool
diversity (so a small pool can't hold them all). Real prompts drive the ollama
agent (best-effort with a 0.5B model)."""

# named workflows -> fixed tool sequences (repeatable, with transition structure)
WORKFLOWS = {
    "code": ["python", "compile", "python", "search", "compile"],
    "data": ["search", "parse", "compress", "parse", "search"],
    "mixed": ["python", "search", "parse", "python", "compile"],
    "rag":  ["search", "search", "parse", "compress", "python"],
}
# repeated order -> the Markov predictor learns transitions over the run
MOCK_TASKS = ["code", "data", "mixed", "rag", "code", "data", "mixed", "rag"]


def mock_sequences():
    return [WORKFLOWS[n] for n in MOCK_TASKS]


REAL_TASKS = [
    "Sort a list of numbers in python, then search for the max, then compress the result.",
    "Search a document, parse the fields, compress the output, parse again.",
    "Write a python function, compile a C helper, run python again, then search docs.",
    "Retrieve context, retrieve more, parse it, compress it, summarize in python.",
]
