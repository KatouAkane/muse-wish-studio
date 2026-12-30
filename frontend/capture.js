class Capture extends AudioWorkletProcessor {
  process(inputs) {
    const block = inputs[0]?.[0];
    if (block) this.port.postMessage([currentFrame,block]);
    return true;
  }
}
registerProcessor("mw-capture",Capture);
