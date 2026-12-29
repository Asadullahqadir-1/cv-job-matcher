# CV Job Matcher

Compares your CV with a job advert and shows what matches, with proof from your own text.

Runs on your own computer with a free local model. No API key, no paid service.

## Set up

Install [Ollama](https://ollama.com) and Python 3.11 or newer, then:

```
ollama create local-ai -f Modelfile
pip install -r requirements.txt
```

If your computer is slow, set the environment variable `OLLAMA_TIMEOUT` to the number of seconds to wait
for a reply. Without it, that is 300.

## Use it

```
python matcher.py example/cv.txt example/job.txt
python matcher.py cv.pdf job.txt
python matcher.py cv.pdf job.txt --missing           # only what your CV does not show
python matcher.py cv.pdf job.txt --save report.txt
python matcher.py cv.pdf job.txt --json              # for other programs
python matcher.py --rank job.txt cv1.pdf cv2.pdf cv3.docx
python matcher.py --rank job.txt cv-folder
```

The CV in `example` is invented. It never mentions Docker, so the report should list Docker as missing.

Each file can be a PDF, a Word file (`.docx`), an OpenDocument file (`.odt`) or plain text.
A job advert can also be a web page that you saved (`.html`).

## How it works

1. The model lists what the job asks for, and marks each item as must-have or nice-to-have.
2. For each item it copies the words in your CV that prove it.
   Email addresses, links and phone numbers are hidden from the model first.
3. Code checks that each quote really is in the CV. Invented experience is thrown away.
4. The score is worked out in code: must-haves count double.

## Limits

- It is a guide for improving your own CV, not a tool for judging other people.
- A scanned PDF is a picture with no text in it, so it cannot be read. You get a clear message.
- The automated tests (`pytest`) use a stand-in for the model. Answer quality with a real model
  has not been measured.
