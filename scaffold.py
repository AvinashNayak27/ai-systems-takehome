import json
import logging
from enum import Enum
from typing import Any

import anthropic
from anthropic import APIError
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ValidationError

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s:%(name)s:%(message)s",
)
logger = logging.getLogger(__name__)


def _log_event(level: int, event: str, **context: Any) -> None:
    """Log structured context; default formatters ignore logging 'extra'."""
    if context:
        logger.log(level, "%s %s", event, json.dumps(context, default=str))
    else:
        logger.log(level, event)

app = FastAPI()
client = anthropic.Anthropic()

VALID_CATEGORIES = ("meals", "travel", "software", "office_supplies", "other")

OUTPUT_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "item": {"type": "string"},
            "amount": {"type": "number"},
            "category": {
                "type": "string",
                "enum": list(VALID_CATEGORIES),
            },
        },
        "required": ["item", "amount", "category"],
        "additionalProperties": False,
    },
}

PARSE_PROMPT = """Parse the receipt below into a JSON array of expense line items.

Each element must have:
- "item": vendor or description (string)
- "amount": dollar amount as a number (no $ sign)
- "category": one of {categories}

Return only valid JSON matching that schema — no markdown, no commentary.

Receipt:
{receipt_text}"""

CORRECT_PROMPT = """Your previous response could not be parsed or validated.

Invalid response:
{bad_response}

Error: {error}

Return a corrected JSON array only. Each element needs "item" (string), "amount" (number), and "category" (one of: {categories})."""


class ExpenseCategory(str, Enum):
    meals = "meals"
    travel = "travel"
    software = "software"
    office_supplies = "office_supplies"
    other = "other"


class LineItem(BaseModel):
    item: str
    amount: float
    category: ExpenseCategory


class ReceiptRequest(BaseModel):
    receipt_text: str


def _output_config() -> dict[str, Any]:
    return {
        "format": {
            "type": "json_schema",
            "schema": OUTPUT_SCHEMA,
        }
    }


def _call_model(messages: list[dict[str, str]]) -> str:
    message = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=1024,
        messages=messages,
        output_config=_output_config(),
    )
    raw = message.content[0].text
    _log_event(logging.INFO, "model response received", raw_response=raw)
    return raw


def _validate_response(raw: str) -> list[LineItem]:
    data = json.loads(raw)
    if not isinstance(data, list):
        raise ValueError("expected a JSON array")
    if len(data) == 0:
        raise ValueError("expected at least one line item")
    return [LineItem.model_validate(item) for item in data]


def _format_validation_error(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
            for err in exc.errors()
        )
    return str(exc)


def _error_response(
    status_code: int,
    error: str,
    message: str,
    *,
    receipt_text: str | None = None,
    raw_response: str | None = None,
    detail: str | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {"error": error, "message": message}
    if detail:
        body["detail"] = detail
    _log_event(
        logging.ERROR,
        "parse_receipt failed",
        error=error,
        message=message,
        detail=detail,
        receipt_text=receipt_text,
        raw_response=raw_response,
    )
    return JSONResponse(status_code=status_code, content=body)


def _parse_and_validate(
    raw: str, receipt_text: str, attempt: str
) -> tuple[list[LineItem] | None, str | None]:
    try:
        items = _validate_response(raw)
    except (json.JSONDecodeError, ValidationError, ValueError) as exc:
        detail = _format_validation_error(exc)
        _log_event(
            logging.WARNING,
            "response validation failed",
            attempt=attempt,
            receipt_text=receipt_text,
            raw_response=raw,
            failure=detail,
        )
        return None, detail

    _log_event(
        logging.INFO,
        "response validated",
        attempt=attempt,
        receipt_text=receipt_text,
        raw_response=raw,
        parsed_result=[item.model_dump() for item in items],
    )
    return items, None


@app.get("/", response_class=HTMLResponse)
def index():
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Receipt Parser</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: "Georgia", "Times New Roman", serif;
      background: #f4efe6;
      color: #4a4339;
      min-height: 100vh;
      line-height: 1.5;
    }
    main {
      max-width: 36rem;
      margin: 0 auto;
      padding: 3rem 1.5rem 4rem;
    }
    h1 {
      font-size: 1.25rem;
      font-weight: 400;
      letter-spacing: 0.04em;
      color: #6b6256;
      margin-bottom: 2rem;
    }
    label {
      display: block;
      font-size: 0.75rem;
      text-transform: uppercase;
      letter-spacing: 0.08em;
      color: #8a8074;
      margin-bottom: 0.5rem;
    }
    textarea {
      width: 100%;
      min-height: 10rem;
      padding: 1rem;
      border: 1px solid #d9cfc0;
      border-radius: 2px;
      background: #faf7f2;
      color: #4a4339;
      font-family: "Menlo", "Consolas", monospace;
      font-size: 0.8125rem;
      resize: vertical;
      outline: none;
    }
    textarea:focus { border-color: #b8a992; }
    .actions {
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
      margin-top: 1rem;
    }
    button {
      padding: 0.6rem 1.4rem;
      border: 1px solid #c4b5a0;
      border-radius: 2px;
      background: #e8dfd0;
      color: #4a4339;
      font-family: inherit;
      font-size: 0.875rem;
      cursor: pointer;
    }
    button:hover { background: #ddd2c0; }
    button:disabled { opacity: 0.5; cursor: wait; }
    button.secondary {
      background: #faf7f2;
      border-color: #d9cfc0;
    }
    button.secondary:hover { background: #f0ebe3; }
    #output {
      margin-top: 2rem;
      display: none;
    }
    #output.visible { display: block; }
    #output pre {
      padding: 1rem;
      background: #faf7f2;
      border: 1px solid #d9cfc0;
      border-radius: 2px;
      font-family: "Menlo", "Consolas", monospace;
      font-size: 0.75rem;
      overflow-x: auto;
      white-space: pre-wrap;
      word-break: break-word;
    }
    #output.error pre {
      border-color: #c9a89a;
      color: #7a5248;
    }
    .status {
      font-size: 0.75rem;
      color: #8a8074;
      margin-bottom: 0.5rem;
    }
  </style>
</head>
<body>
  <main>
    <h1>Receipt Parser</h1>
    <form id="form">
      <label for="receipt">Receipt text</label>
      <textarea id="receipt" name="receipt" placeholder="Paste a receipt or load an example"></textarea>
      <div class="actions">
        <button type="button" class="secondary" id="example">Load example</button>
        <button type="submit" id="submit">Parse</button>
      </div>
    </form>
    <section id="output">
      <p class="status" id="status"></p>
      <pre id="result"></pre>
    </section>
  </main>
  <script>
    const form = document.getElementById("form");
    const receipt = document.getElementById("receipt");
    const submit = document.getElementById("submit");
    const exampleBtn = document.getElementById("example");
    const output = document.getElementById("output");
    const status = document.getElementById("status");
    const result = document.getElementById("result");

    const examples = [
      "Uber Eats       $34.20\\nAWS invoice     $412.00\\nOffice Depot    $28.50\\nDelta Airlines  $890.00",
      "Starbucks downtown    $12.45\\nGitHub Pro             $4.00\\nStaples - printer paper $19.99\\nUnited Airlines LAX-SFO $245.00\\nCoursera course         $89.00",
      "Chipotle catering     $186.30\\nNotion Team plan      $96.00\\nLyft to client mtg    $28.75\\nMarriott Hotel        $412.18\\nE-ZPass toll            $8.50",
      "Sweetgreen            $18.50\\nZoom annual           $149.90\\nFedEx Office          $6.25\\nSouthwest Airlines    $312.40\\nGoogle Ads              $250.00",
    ];

    let exampleIndex = 0;

    exampleBtn.addEventListener("click", () => {
      receipt.value = examples[exampleIndex];
      exampleIndex = (exampleIndex + 1) % examples.length;
      receipt.focus();
    });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const text = receipt.value.trim();
      if (!text) return;

      submit.disabled = true;
      output.classList.add("visible");
      output.classList.remove("error");
      status.textContent = "Parsing…";
      result.textContent = "";

      try {
        const res = await fetch("/parse", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ receipt_text: text }),
        });
        const data = await res.json();
        if (!res.ok) {
          output.classList.add("error");
          status.textContent = "Error";
          result.textContent = JSON.stringify(data, null, 2);
          return;
        }
        status.textContent = "Result";
        result.textContent = JSON.stringify(data.result, null, 2);
      } catch (err) {
        output.classList.add("error");
        status.textContent = "Error";
        result.textContent = String(err);
      } finally {
        submit.disabled = false;
      }
    });
  </script>
</body>
</html>"""


@app.post("/parse")
def parse_receipt(request: ReceiptRequest):
    receipt_text = request.receipt_text.strip()
    if not receipt_text:
        return _error_response(400, "invalid_input", "Receipt text is empty")

    categories = ", ".join(VALID_CATEGORIES)
    messages: list[dict[str, str]] = [
        {
            "role": "user",
            "content": PARSE_PROMPT.format(
                receipt_text=receipt_text,
                categories=categories,
            ),
        }
    ]

    _log_event(logging.INFO, "parse_receipt started", receipt_text=receipt_text)

    try:
        raw = _call_model(messages)
    except APIError as exc:
        return _error_response(
            502,
            "api_error",
            "Model API request failed",
            receipt_text=receipt_text,
            detail=str(exc),
        )

    items, validation_error = _parse_and_validate(raw, receipt_text, "initial")
    if items is not None:
        return {"result": [item.model_dump() for item in items]}

    _log_event(
        logging.INFO,
        "retrying with corrective prompt",
        receipt_text=receipt_text,
        raw_response=raw,
        failure=validation_error,
    )

    messages.extend(
        [
            {"role": "assistant", "content": raw},
            {
                "role": "user",
                "content": CORRECT_PROMPT.format(
                    bad_response=raw,
                    error=validation_error,
                    categories=categories,
                ),
            },
        ]
    )

    try:
        raw_retry = _call_model(messages)
    except APIError as exc:
        return _error_response(
            502,
            "api_error",
            "Model API request failed on retry",
            receipt_text=receipt_text,
            raw_response=raw,
            detail=str(exc),
        )

    items, validation_error = _parse_and_validate(raw_retry, receipt_text, "retry")
    if items is not None:
        return {"result": [item.model_dump() for item in items]}

    return _error_response(
        422,
        "parse_failed",
        "Could not parse model output after retry",
        receipt_text=receipt_text,
        raw_response=raw_retry,
        detail=validation_error,
    )
