[![CI](https://github.com/ekselgabriel/rubberduck/actions/workflows/ci.yml/badge.svg)](https://github.com/ekselgabriel/rubberduck/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

# 🐤 rubberduck

**An AI that refuses to answer. It only asks questions. And that's why you'll solve your bug faster.**

![rubberduck demo](assets/demo.gif)

```
$ rubberduck "I'm getting a null pointer in my auth service"

🐤  What evidence do you have that the pointer is actually null?

> well the error message says NullPointerException

   What does the error message not tell you?

> ...hmm. It doesn't say which object is null.

      Which line threw it?

> line 42. user.getId()

         Can getId() return null, or can user be null?

> ...oh. user can be null when the session expired.

            What assumption about user did you not verify?
```

---

## Why?

Every AI tool today **gives you answers**. ChatGPT, Copilot, Claude — they rush to solve your problem for you.

That's the problem.

When someone hands you the answer, you don't build the mental model. You paste the fix, the bug disappears, and three weeks later it comes back with friends.

**rubberduck does the opposite.** It never answers. It never writes code. It never explains. It only asks questions — sharp, relentless, Socratic questions that force you to verbalize your assumptions and find the gap yourself.

It's the senior engineer who refuses to give you the answer because they know you'll learn more finding it.

It's rubber duck debugging, but the duck actually pushes back.

---

## Install

```bash
pip install git+https://github.com/ekselgabriel/rubberduck.git
```

Or clone locally for development:

```bash
git clone https://github.com/ekselgabriel/rubberduck.git
cd rubberduck
pip install -e .
```

Set up your LLM endpoint:

```bash
cp .env.example .env
# Edit .env — point to your OpenAI-compatible API
```

```env
# Example 1: OpenAI
ROUTER_BASE_URL=https://api.openai.com/v1
ROUTER_API_KEY=sk-...
RUBBERDUCK_MODEL=gpt-4o-mini

# Example 2: Ollama (free & local)
# ROUTER_BASE_URL=http://localhost:11434/v1
# ROUTER_API_KEY=ollama
# RUBBERDUCK_MODEL=llama3.2

# Example 3: 9router
# ROUTER_BASE_URL=http://localhost:20128/v1
# ROUTER_API_KEY=sk-9routerdefaultkey
# RUBBERDUCK_MODEL=cbai/glm-5.2

RUBBERDUCK_TONE=stoic
```

Any OpenAI-compatible endpoint works (GLM, OpenAI, Ollama, LM Studio, etc).

---

## Usage

```bash
# Start a session — describe your problem
rubberduck "I'm stuck on a memory leak in my Go service"

# Feed a file as context
rubberduck -f src/auth.py

# Pipe a file
rubberduck < src/auth.py

# Question your latest git changes
rubberduck --diff

# Pure interactive — just start talking
rubberduck

# Save & resume debugging sessions
rubberduck -f src/auth.py --save auth-bug
rubberduck --resume auth-bug
rubberduck --list
rubberduck --delete auth-bug

# Export question trace as Markdown
rubberduck "I'm stuck on a race condition" --export trace.md
```

### In-session commands

| Command | What it does |
|---------|-------------|
| `/quit` | Exit. Shows all questions asked. |
| `/history` | Show every question rubberduck asked you so far. |
| `/again` | Ask the question differently. |
| `/tone stoic` | Switch tone mid-session (stoic / socratic / curious). |

---

## Tones

rubberduck has three personalities. Same rule applies to all: **never answer, only ask.**

| Tone | Vibe | Example question |
|------|------|-----------------|
| **stoic** *(default)* | Direct, sharp, no warmth. Cuts through rambling. | "What assumption have you not tested?" |
| **socratic** | Patient, layered. Each question goes one deeper. | "What did you mean by 'it works'?" |
| **curious** | Warm but relentless. Like a smart curious friend. | "What made you assume the input is valid?" |

Switch mid-session:

```bash
> /tone curious
# rubberduck is now warm and curious
```

---

## The Philosophy

> *"The senior engineer who refuses to give you the answer because they know you'll learn more finding it."*

Most AI tools optimize for **speed of resolution**. rubberduck optimizes for **depth of understanding.**

The bet: if you're forced to answer 5 sharp questions about your bug, you will:

1. Find the actual root cause (not the symptom)
2. Understand why it happened
3. Not repeat it next month

Every question rubberduck asks is recorded. At the end of the session, you get a list of every question — a debugging trace of your own thinking.

```
────────────── Questions rubberduck asked you ──────────────
  1. What are you trying to do?
  2. What evidence do you have that the pointer is null?
  3. What does the error message not tell you?
  4. Which line threw it?
  5. Can getId() return null, or can user be null?
  6. What assumption about user did you not verify?
──────────────────────────────────────────────────────────

Go test it.
```

---

## How it works

```
You describe a problem / feed a file
         │
         ▼
   ┌─────────────┐
   │ rubberduck  │  System prompt locks it:
   │   (LLM)     │  "You NEVER answer. Only ask.
   │             │   One question. Two sentences max."
   └──────┬──────┘
          │
          ▼
   You answer → rubberduck asks a deeper question
          │
          ▼
   Repeat until you find it yourself
          │
          ▼
   Exit → full question history printed
```

The system prompt is the whole product. It's engineered to:
- **Refuse** to answer, even if you beg
- **Redirect** your questions back as deeper questions
- **Cut through** rambling with a single pointed question
- **Never repeat** a question already asked
- **Stop** when you say you solved it

---

## Requirements

- Python ≥ 3.10
- Any OpenAI-compatible LLM endpoint (GLM, OpenAI, Ollama, LM Studio, vLLM, etc.)

---

## License

MIT

---

<div align="center">

**rubberduck won't help you. That's how it helps you.**

🐤

</div>
