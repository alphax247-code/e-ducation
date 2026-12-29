/* Quality ladder. Audio is always kept; picture is traded away step by step. */
export const AUDIO_ONLY = 0, SLIDES = 1, LOW = 2, MEDIUM = 3, HIGH = 4;
export const NAMES = ["Audio only", "Slides", "Low video", "Medium video", "Full video"];

/* Teacher -> student. `jitter` is how many milliseconds the receiver buffers to ride out gaps. */
export const TEACHER = [
  { audio: 14_000, video: null, stills: false, jitter: 600 },
  { audio: 14_000, video: null, stills: true, jitter: 600 },
  { audio: 18_000, video: { maxBitrate: 100_000, scale: 2, fps: 10 }, stills: false, jitter: 400 },
  { audio: 24_000, video: { maxBitrate: 260_000, scale: 1.33, fps: 15 }, stills: false, jitter: 200 },
  { audio: 32_000, video: { maxBitrate: 700_000, scale: 1, fps: 24 }, stills: false, jitter: 100 },
];
/* Student -> teacher: smaller, and dropped entirely on the two lowest steps. */
export const STUDENT = [
  { audio: 12_000, video: null },
  { audio: 14_000, video: null },
  { audio: 16_000, video: { maxBitrate: 60_000, scale: 2.5, fps: 8 } },
  { audio: 24_000, video: { maxBitrate: 140_000, scale: 2, fps: 12 } },
  { audio: 28_000, video: { maxBitrate: 220_000, scale: 1.5, fps: 15 } },
];
export const CHOICES = [["4", "Automatic"], ["2", "Save data (low video)"], ["1", "Slides and sound"], ["0", "Sound only"]];
