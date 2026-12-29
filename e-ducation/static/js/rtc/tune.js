/* Speech-friendly Opus: loss repair, silence suppression, mono, and fewer, fuller packets. */
const OPUS = { useinbandfec: 1, usedtx: 1, stereo: 0, "sprop-stereo": 0, maxaveragebitrate: 32000 };

export function tuneSdp(description) {
  const lines = description.sdp.split("\r\n");
  const opus = lines.map((l) => /^a=rtpmap:(\d+) opus\//i.exec(l)?.[1]).find(Boolean);
  if (!opus) return description;
  const out = [];
  let inAudio = false;
  for (const line of lines) {
    if (line.startsWith("m=")) inAudio = line.startsWith("m=audio");
    if (inAudio && /^a=(ptime|maxptime):/.test(line)) continue;
    if (line.startsWith(`a=fmtp:${opus} `)) {
      const params = new Map(line.slice(line.indexOf(" ") + 1).split(";").map((p) => p.trim().split("=")));
      for (const [k, v] of Object.entries(OPUS)) params.set(k, v);
      out.push(`a=fmtp:${opus} ` + [...params].map(([k, v]) => `${k}=${v}`).join(";"), "a=ptime:40", "a=maxptime:60");
    } else out.push(line);
  }
  return { type: description.type, sdp: out.join("\r\n") };
}
