# Dyno: answers for the Microsoft Store form

Copy each answer into the matching box in Partner Center.

## Name
First choice: **Dyno**. If it's taken: Dyno Bench, Dyno Local. The Store rejects names with extra keywords in them, so keep it short.

## Pricing and availability
All markets, public, **Free**.

## Properties
- **Category:** Utilities & tools
- **Does it access, collect or transmit personal information?** Yes (it opens files that can contain it, even though it never sends them to you)
- **Privacy policy:** https://iseetpanja212.github.io/dyno/privacy.html
- **Website:** https://iseetpanja212.github.io/dyno/
- **Support contact:** iseetpanja.work@gmail.com
- **Uses live generative AI?** Yes

## Age ratings
Choose the utility or productivity type. No violence, no sexual content, no gambling, no purchases, no chat between users, no sharing of location. It does generate text with an AI model, so answer yes if asked about AI content.

## Packages
Upload `Dyno.msix`. Desktop only.

**Why it needs runFullTrust:**

> This is a standard desktop app (Win32, written in Python) packaged as MSIX, so it needs runFullTrust to start. It reads the graphics card and memory size, opens AI model files people already have, and talks to AI engines running on the same computer at localhost. It installs no drivers or services and never asks for administrator rights.

## Store listing (English, United States)
**Short description**

> See if an AI model will run on your PC and how fast, before you download it. Then test it for real.

**Description**

```
To test speed, Dyno requires an app that runs AI models on your computer, such as LM Studio, Ollama or llama.cpp, with a model downloaded. Predictions work without one.

Predict: pick an AI model file, paste a Hugging Face link or type a model's size. Dyno works out whether it fits your graphics card and memory, how fast it should write, and what to change if it doesn't fit.

Test: put up to four models or engines side by side and press Start. A dial follows each one live. Afterwards Dyno says in plain language how long a one-page answer or a ten-page report would take, which one to use, and when the difference is too small to matter.

Learn: each test corrects the next prediction for your computer.

Tests use live generative AI: the model you chose answers 25 built-in questions, which Dyno checks against fixed answers. Its replies appear in the report. "Report a bad AI result" in the sidebar tells me about anything harmful.

Predictions are estimates, given as a range. Results depend on your computer and what else is running. The graphics card is found automatically for NVIDIA cards, and you can set others yourself.

Tests run on your computer. Dyno only goes online when you paste a Hugging Face link. There is no account, no server and no tracking.

The names of engines and models belong to their owners. Dyno is independent and isn't endorsed by them.
```

**Product features** (one per box)

- Tells you if an AI model fits your computer before you download it
- Predicts speed as an honest range
- Tests up to four models or engines side by side
- Checks answers as well as speed
- Explains results in plain language
- Learns from each test on your computer
- Saves full reports

**Search terms** (one per box)

- local AI
- AI benchmark
- LLM speed
- GPU memory
- AI model test
- GGUF
- VRAM

**Screenshots**, from `store/listing`, with captions

1. `1-predict.png`: Will it run, and how fast?
2. `2-test.png`: Two engines side by side (sample numbers)
3. `3-four-models.png`: Up to four at once (sample numbers)
4. `4-speed.png`: Speed as prompts get longer (sample numbers)

**Store logos:** `box-art-1080x1080.png`, `poster-720x1080.png`, `logo-300x300.png`

**Copyright:** Copyright 2026 Iseet Panja

## Notes for certification

> No sign-in needed. Predictions: open the app, choose Predict, open "Type the numbers instead", enter 8 and press Predict. Results: choose Test and press "See a sample result". Live test: install Ollama from ollama.com, run "ollama pull qwen3:8b", press "Look again", then "Start test". The app uses live generative AI from a model the user installs on their own computer. Users can report content with "Report a bad AI result" in the sidebar, which emails me.
