# Chrome Web Store: Dyno

Upload `Dyno for the Chrome Web Store.zip`, then copy these answers into the form.

## Store listing

**Title** and **summary** come from the extension itself.

**Description**

```
Will that AI model run on your PC, and how fast? See it on the model's Hugging Face page, before you download it.

SPEED, NOT JUST SIZE
Fitting in memory is only half the story. Dyno estimates how many tokens a second each file would write on your computer. About 6 keeps up with your reading.

PICK THE RIGHT FILE
Models come in many sizes with names like Q4_K_M and Q8_0. Dyno compares every one and marks the best quality that still runs well for you.

TELL IT ONCE
Choose your graphics card and memory. Dyno often spots the card by itself.

NO BIG DOWNLOAD
It reads the few megabytes at the start of one file, never the whole model.

GOOD TO KNOW
Speeds are estimates, shown as a range. Real results depend on your computer and the app you use. It works on models with GGUF files, the kind LM Studio, Ollama and llama.cpp run. Most NVIDIA RTX cards are listed, and you can type in the numbers for any other card.

PRIVATE BY DESIGN
Your details stay in Chrome. Dyno talks only to Hugging Face. No account, no tracking.

Free and open source. The Dyno app for Windows tests the real speed. Dyno is independent and isn't made or endorsed by Hugging Face or NVIDIA.
```

**Category:** Developer Tools
**Language:** English

**Pictures** (in `store/chrome`)
- Store icon: `icon128.png`
- Screenshots, in this order: `1-opening`, `2-speeds`, `3-best-size`, `4-your-computer`
- Small promo tile: `small-promo-440x280.png`
- Marquee promo tile: `marquee-1400x560.png`

**Website:** https://iseetpanja212.github.io/dyno/
**Support:** https://github.com/IseetPanja212/dyno/issues

## Privacy

**Single purpose**

> Dyno shows how fast an AI model would run on your computer, on that model's Hugging Face page.

**Why each permission is needed**

- `storage`: keeps your graphics card and memory choice, and the results for the last 60 models, in Chrome.
- Site (huggingface.co): Dyno shows its card on model pages, and reads the model's file list and the start of one file to work out the speed.

**Are you using remote code?** No, I am not using remote code.

**Data usage:** tick nothing in the list of data you collect, because nothing is sent to me or anyone working for me. Then read the three statements underneath and tick them yourself if you agree.

**Privacy policy:** https://iseetpanja212.github.io/dyno/privacy.html

## Distribution

Free, public, all regions.

## Test instructions

> No account is needed. Open https://huggingface.co/Qwen/Qwen3-8B-GGUF. A card appears at the bottom right. If it asks, choose any graphics card and press Save. It then lists the estimated speed of each file. Pages without GGUF files show nothing.
