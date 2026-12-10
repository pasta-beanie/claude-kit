# LinkedIn post: claude-kit (10 Dec 2026)

Carousel: upload `carousel.pdf` as a document, or the seven PNGs (1080 x 1350) as images, in this order:
1. `1-s1.png`: the hook. "I gave my AI assistant senses", over the ears spectrogram of a Synestharium track.
2. `2-s2.png`: ears. The spectrogram and ears' own one-line description.
3. `3-s3.png`: eyes. Three frames of the sphere-states spirals render and the 4.75 s brightness pulse it found.
4. `4-s4.png`: interoception. checkup and pi, before and after.
5. `5-s5.png`: brakes. guard and proof catching planted problems.
6. `6-s6.png`: ding. The two chimes, drawn from their audio.
7. `7-s7.png`: used the same evening, and the fourteen commands as a nervous system.

Rebuild the slides: `.venv/bin/python -P docs/posts/2026-12-10-linkedin-claude-kit/make_slides.py` from the kit folder.

---

I gave my AI assistant senses.

I make most of my work through Claude Code: I direct, it builds. Most of that work is sound and image, and Claude can't hear or see. It also can't feel the machine it runs on, so it will happily fill a disk or leave a server running.

So today I asked it to build whatever tools it needed to work on my Mac without wearing it out. It started by lifting Ears, the listening module from my generative music system sonic-bin, into a kit it can use from any folder. By the evening the kit had fourteen commands, and they sort neatly into a small nervous system:

→ Senses pointed outward. ears turns any audio file into measurements, pictures and a one-line description. eyes does the same for video: contact sheets, motion, cuts, and a rough check for strobing.
→ A sense of its own body. checkup, space and pi read the state of the Mac and of the Raspberry Pi that breeds my music. repos and today keep track of the work.
→ Brakes. guard checks every push for secrets and for media that isn't mine to publish. proof checks every post against my writing rules. This one went through it.
→ Actions. ding chimes when a long job ends, loud sets audio to a platform's loudness, offload moves big folders to another drive and proves the copy is whole.

What happened on day one (evidence: one Mac, one day):
→ The first checkup found the disk 98% full, with 4 GB free. Clearing caches that rebuild themselves brought it to 10.5 GB.
→ pi found the Raspberry Pi's code seven commits behind and a stale failed timer. Both were fixed without stopping the breeder, which bred over a thousand sound organisms today.
→ guard caught every secret I planted in a test repo. My two public repos came back clean.
→ ding's chime is synthesized in plain Python. Claude can't hear it, so it ran the chime through ears: E falling to D sharp, 330 to 311 Hz, as designed.
→ The same evening, other Claude sessions working on my TouchDesigner pieces used eyes 41 times and ears 21 times, checking renders before describing them to me. They found the tools through one line in my workspace notes.

Why frame it as senses? (Speculation, not a claim about AI minds.) In neuroscience, interoception is the brain's sense of the body's inner state. Some researchers argue that feelings and the sense of self are built on it. I'm not saying a disk check gives software feelings. But as a design brief the analogy earned its keep. An agent that can only act will run a machine into the ground. Give it cheap ways to notice its surroundings and its own body, and some brakes, and it starts looking after the place.

Every command reads and reports. Nothing deletes, stops or deploys on its own. It's public on GitHub, built for my setup, so expect to change a few paths: github.com/pasta-beanie/claude-kit

## References

A. D. (Bud) Craig, "How do you feel? Interoception: the sense of the physiological condition of the body", Nature Reviews Neuroscience 3, 655 to 666 (2002). https://doi.org/10.1038/nrn894
Anil K. Seth, "Interoceptive inference, emotion, and the embodied self", Trends in Cognitive Sciences 17(11), 565 to 573 (2013). https://doi.org/10.1016/j.tics.2013.09.007

#CreativeCoding #ClaudeCode #Neuroscience #GenerativeArt #OpenSource

---

Alt text:
1. Title "I gave my AI assistant senses." above a purple and orange spectrogram: many fine horizontal tone lines, a column of thin vertical clicks at the top right, and bright stepped bass notes at the bottom right.
2. "It can't hear. So it measures." A spectrogram of 30 seconds of music, then ears' description, "A moderate, warm, pure-toned texture: sparse and loosely periodic, constantly changing", and its numbers: -20.4 LUFS, brightness 543 Hz, 6 steady partials, the tone at 660 Hz beating twice a second.
3. "It can't watch. So it looks closely." Three frames of a black and white sphere covered in swirling spiral patterns, then a violet line of brightness over 15 seconds rising and falling in three even waves, with the quote "Brightness pulses every 4.75 s."
4. "A sense of its own body." A terminal: checkup warns the disk is getting full with 4 GB free; pi shows the breeder and public radio running and the Pi's code 7 commits behind; after caches are cleared and the Pi is updated, 10.5 GB free and "All well on the Pi."
5. "And brakes." Two terminals. guard stops a push for a .env file, a masked AWS key, a masked GitHub token and a 12 MB file. proof flags an em dash as a must-fix, then an uncited "Studies show" and mixed colour/color spelling.
6. "It made its own notification sound. Then it listened to it." Two spectrograms: the success chime as three rising bell lines at 587, 880 and 1175 Hz; the failure chime zoomed in, a line at 330 Hz fading as a line at 311 Hz takes over.
7. "The same evening, other Claude sessions used it 62 times." 41 looks and 21 listens, then four boxes: Exteroception (ears, eyes, osc), Interoception (checkup, space, pi, repos, today), Inhibition (guard, proof, wrapup), Action (ding, loud, offload).
