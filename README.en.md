[Türkçe](README.md) | **English**

# Slendergun Puppet Studio

A Blender add-on that puts a 3D mannequin in place of each person in a photo, lets you animate them like puppets, and uses an AI video generator to apply that motion to the photo.

[![The photo before, the mannequin in Blender, and the animated result](gorsel/once-sonra.webp)](gorsel/once-sonra.mp4)

*Left: an AI-generated photo. Middle: the mannequin in Blender. Right: the Gemini Omni result.*

1. Open a photo. The add-on detects the people and places a mannequin over each one.
2. Animate the mannequins with ready-made motions, with control rings, or by recording your mouse live. You can also transfer head and face motion from a video.
3. Upload the motion to Kling yourself, or generate the video with Gemini Omni through your own Google Cloud account (paid).
4. The add-on makes a vertical comparison video with the result on top and the Blender view below.

> **Interface language:** English and Turkish. The add-on uses Turkish if Blender or Windows is in Turkish, and English otherwise. To change it, use the **EN** / **TR** menu in the header of the first panel section. Blender's add-on list shows the Turkish name, *Kukla Stüdyosu*.

## Requirements

- Windows (64-bit)
- Blender 5.3 or later

## Installation

1. Download `kukla_studyosu-1.2.0.zip` from the [Releases](../../releases) page.
2. Drag the file onto the Blender window, drop it and confirm.
3. Press `N` in the 3D viewport and click the **Puppet** tab (**Kukla** in Turkish) on the right.

## Usage

The panel has five sections, used from top to bottom.

### 1. Photo

Open your photo with *Choose Photo* and set *Length (s)* to between 3 and 10 seconds.

### 2. People

| Button | What it does |
|---|---|
| *Detect People* | Detects people and places a mannequin over each one |
| *Add by Hand* | Adds a mannequin by hand for a person who was missed |
| *Move* | Moves the mannequin with the mouse; click to place it, `Esc` to cancel |
| *Forward* / *Back* | Brings the mannequin forward or sends it back |
| *Height*, *Head*, *Female Build*, *Weight* | Make the mannequin look more like the person in the photo |

A short English description in the box next to each person, such as "red hat", helps the AI tell people apart.

### 3. Motion

Go to a frame on the timeline and press a motion button. The motion starts at that frame.

| Button | Motion |
|---|---|
| *Look at Camera* | Turn the head, and the body if needed, towards the camera |
| *Smile* | Smile with the teeth showing |
| *Wave Right* / *Wave Left* | Wave the person's own right / left hand |
| *Nod Yes* / *Shake No* | Nod / shake the head |
| *Blink* / *Wink* | Close and open both eyes / the left eye |
| *Surprise* | Raise the eyebrows and open the mouth a little |
| *Relax Face* | Reset the facial expression |
| *Photo Pose* | Return to the pose in the photo |
| *Add Liveliness* | Add light breathing and blinking |

- **Rings:** click the head or body ring, press `R` twice and move the mouse to turn it, or press `R` once to tilt it. Changes are saved to the current frame.
- ***Live Recording*:** move the selected ring with the mouse and your movement is recorded.
- ***From Video*:** see below.

### 4. AI video

**Kling, manual upload.** *Prepare Kling Package* writes three files: the photo, `hareket.mp4` (the motion) and `istem.txt` (the prompt). Upload them to your own account at kling.ai. Use Motion Control for a photo of one person and Omni (multi-reference) for several people.

**Google Omni, paid.** *Generate with Omni (Paid)* sends the photo, the mannequin video and the prompt to Google and downloads the result next to your photo. Set it up once:

1. Install the Google Cloud CLI and sign in with `gcloud auth login`.
2. Enable the *Vertex AI API* in a project that has billing turned on.
3. In Blender, turn on *Edit › Preferences › System › Network › Allow Online Access*.

The add-on shows the estimated price and asks for your approval before every generation. A 5-second 720p video costs about $0.39 (December 2026 list price, before tax).

### 5. Comparison video

Pick the video you downloaded from Kling, or press *Combine with Omni Video*.

## Transferring motion from a video

Instead of animating by hand, you can act out the motion yourself and film it with a phone or webcam.

1. Select a mannequin and go to the frame where the motion should start.
2. Press *From Video* and choose the video.
3. The mannequin copies the head turns, smile, mouth, eyebrows, blinks and gaze of the person in the video.

Options in the file window:

| Option | Meaning |
|---|---|
| *Start in Video (s)* | Skip this many seconds at the start of the video |
| *From Current Pose* | Start from the mannequin's current pose and turn as much as you turn |
| *As in the Video* | Look at the camera whenever you look at the camera |
| *Swap Left and Right* | Turn this on if the mannequin turns the wrong way |

- The body, arms and hands are not transferred. Use the ready-made motions and *Live Recording* for those.
- If the video shows several people, the one with the largest face is followed.
- Beyond a head turn of about 45 degrees, the direction is estimated and the facial expression is not read.

## Known limits

- People who are turned sideways, partly hidden or cut off by the frame may be placed wrongly. Correct them by hand.
- Omni can exaggerate motion: in one test the head turned two to three times as far as the mannequin's. Keep head movements small.
- Omni only produces 16:9 and 9:16. Other photos are sent with black borders, which are cropped from the result.
- Google may reject photos of well-known people or children.

The full guide is in Turkish: [BENIOKU.md](kukla_studyosu/BENIOKU.md).

## Privacy

People are detected and videos are read on your own computer. Your photo is sent to Google only if you approve *Generate with Omni*. The video you take motion from is never sent anywhere. Make sure you have permission to use images of real people.

## Development

| Path | Contents |
|---|---|
| `kukla_studyosu/` | Add-on source, models and libraries |
| `yapim/varlik_uret.py` | Builds the `varlik/kukla.blend` mannequin from [Google GNM](https://github.com/google/GNM) data |

To build the installation file:

```
blender --command extension build --source-dir kukla_studyosu
```

## License

Copyright © 2026 hasanimer. The add-on code is licensed under [GPL-3.0-or-later](LICENSE). The licenses of the bundled GNM, MediaPipe, Abseil, FlatBuffers and Syne components are listed [here](kukla_studyosu/lisanslar/BILDIRIM.md) (in Turkish).
