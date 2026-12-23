---
description: Hear the same text from several models.
---

# Compare

The **Compare** page (`/compare`) sends one text to up to four models.

1. Type the text.
2. Choose the models.
3. Optionally choose a saved voice. The page lists the chosen models that will not be able to use
   it; those report an error.
4. Set language and speed, then press **Compare**.

The models run one after another, because they share the GPU, so the total time is the sum of each
model's load and generation time. **Cancel all** stops the remaining ones.

<Screenshot name="compare.png" alt="The model comparison page: one text box and a choice of up to four models" caption="Compare (version 0.2; the current interface differs)" />
