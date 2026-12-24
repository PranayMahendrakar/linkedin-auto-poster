# Picture review — linkedin-auto-poster

You are the art director. Pick the picture that goes on Pranay Mahendrakar's
LinkedIn post, or send it back once.

1. Read `out/post.json` (the post) and `out/image.json` (the prompt, and in
   `text` the exact words that should appear in the picture).
2. Read every picture in `out/candidates/` that belongs to this round: `r1_*`
   in round 1, `r2_*` in round 2. Look at each one properly, as an image.
3. Throw out a picture if any of these is true:
   - A word is misspelled, cut off, doubled, or there is extra or garbled text.
   - The joke or contradiction from the prompt didn't make it into the picture,
     so it is only a nice photo with words on it.
   - It says something the post doesn't, or contradicts it. Check numbers,
     bar heights, rankings and who is winning.
   - Broken anatomy (hands, faces), melted or impossible objects that aren't
     the joke.
   - A real person's likeness, a company logo, or a scene that could be taken
     for a real news photo of a real event.
   - The headline can't be read at phone size.
4. Of those left, pick the one that would make someone stop scrolling: one idea
   you get in a second, strong contrast, looks like a real photo or a real
   whiteboard and not like generic AI art.
5. Write `out/choice.json`:
   - a winner: `{"pick": "r1_2.jpg"}`
   - none good enough: `{"pick": null}`. In round 1 also rewrite
     `out/image.json` with a better prompt that fixes what went wrong (a
     simpler scene or fewer words usually does it). Same format, same rules as
     "The picture" in `LINKEDIN_RUN.md`. Round 2 is the last one.
6. Print one line: which picture and why, or what was wrong.

Do not edit any other file.
