"""Talks to Ollama on this computer and nothing else, so it needs no API key and costs nothing."""
import os
import sys
from urllib.parse import urlsplit

import openai
from pydantic import BaseModel, ValidationError

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "host.docker.internal"}


def settings() -> tuple[str, str]:
    url = os.getenv("OLLAMA_URL") or "http://localhost:11434/v1"
    model = os.getenv("OLLAMA_MODEL") or "local-ai"
    if urlsplit(url).hostname not in LOCAL_HOSTS:
        raise RuntimeError("OLLAMA_URL must point to this computer.")
    if model.endswith("cloud"):
        raise RuntimeError("Choose a model that runs on this computer, not a cloud model.")
    return url, model


def timeout() -> float:
    """How many seconds to wait for a reply. A computer without a graphics card can need more than 5 minutes."""
    text = os.getenv("OLLAMA_TIMEOUT") or "300"
    if not text.isdecimal() or int(text) < 1:
        raise RuntimeError("OLLAMA_TIMEOUT must be a whole number of seconds, such as 600.")
    return float(text)


def _client() -> openai.OpenAI:
    return openai.OpenAI(api_key="ollama", base_url=settings()[0], timeout=timeout(), max_retries=1)


def ask(system: str, user, **options) -> str:
    """One question, one answer. `user` is text, or a list of parts when sending an image."""
    reply = _client().chat.completions.create(
        model=settings()[1], temperature=0,
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}], **options)
    return reply.choices[0].message.content or ""


def ask_json(system: str, user, shape: type[BaseModel], attempts: int = 2):
    """Ask for data in a fixed shape. A reply that does not fit is rejected and asked for again."""
    form = {"type": "json_schema", "json_schema": {"name": shape.__name__, "schema": shape.model_json_schema()}}
    for attempt in range(attempts):
        try:
            return shape.model_validate_json(ask(system, user, response_format=form))
        except ValidationError:
            if attempt == attempts - 1:
                raise RuntimeError("The model did not reply in the expected format. Try again.") from None


def embed(texts: list[str]) -> list[list[float]]:
    """Turn texts into vectors, so that similar meanings are close together."""
    model = os.getenv("OLLAMA_EMBED_MODEL") or "nomic-embed-text"
    settings()  # refuses anything that is not local
    return [d.embedding for d in _client().embeddings.create(model=model, input=texts).data]


def run_cli(main) -> None:
    """Show the usual problems as one clear line."""
    # When output goes to a file, Windows uses an old encoding that cannot hold Urdu and many symbols
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("\nStopped.")
    except openai.APITimeoutError:
        sys.exit("The model took too long. Try a smaller one (see Modelfile), or wait longer by setting OLLAMA_TIMEOUT to 900.")
    except openai.APIConnectionError:
        sys.exit("Ollama is not running. Start it and try again.")
    except openai.NotFoundError as e:
        sys.exit(f"A model is missing. See the setup steps in README.md. ({e})")
    except FileNotFoundError as e:
        sys.exit(f"Error: {e.filename or e} was not found. Check the name and the folder.")
    except PermissionError as e:
        sys.exit(f"Error: {e.filename or e} cannot be opened. If another program such as Excel has it open, close it there first.")
    except UnicodeDecodeError:
        sys.exit("Error: that file is not saved as UTF-8 text. In Notepad, choose Save As, then Encoding: UTF-8.")
    except (RuntimeError, ValueError, OSError) as e:
        sys.exit(f"Error: {e}")
