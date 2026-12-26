// The processor forwards microphone samples only after the user starts recording.
// Its output stays silent to prevent an acoustic feedback loop.
class Capture extends AudioWorkletProcessor {
  process(inputs) {
    const data = inputs[0]?.[0];
    if (data) this.port.postMessage(data.slice());
    return true;
  }
}
registerProcessor("capture", Capture);
