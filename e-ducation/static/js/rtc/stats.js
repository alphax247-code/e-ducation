/* What the other end reports about the packets we send. */
export function createMeter(pc) {
  let last = null;
  return async function read() {
    let loss = 0, rtt = 0, available = null, bytes = 0, heard = false;
    const report = await pc.getStats();
    report.forEach((s) => {
      if (s.type === "remote-inbound-rtp") { heard = true; loss = Math.max(loss, s.fractionLost || 0); }
      if (s.type === "outbound-rtp") bytes += s.bytesSent + (s.headerBytesSent || 0);
      if (s.type === "candidate-pair" && s.nominated && s.state === "succeeded") {
        rtt = (s.currentRoundTripTime || 0) * 1000;
        if (s.availableOutgoingBitrate) available = s.availableOutgoingBitrate / 1000;
      }
    });
    const at = performance.now();
    const kbps = last ? Math.max(0, ((bytes - last.bytes) * 8) / (at - last.at)) : 0;
    last = { bytes, at };
    return { loss, rtt, available, kbps, heard };
  };
}
