class PCM16Downsampler extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.targetRate = options.processorOptions?.targetSampleRate || 16000;
    this.ratio = sampleRate / this.targetRate;
    this.position = 0;
    this.pending = [];
    this.chunkSize = Math.round(this.targetRate * 0.02); // Gemini Live recommends 20–40 ms audio chunks.
    this.outputChunk = new Int16Array(this.chunkSize);
    this.outputLength = 0;
  }

  process(inputs) {
    const input = inputs[0]?.[0];
    if (!input) return true;
    const samples = this.pending.concat(Array.from(input));
    const out = [];
    while (this.position + 1 < samples.length) {
      const i = Math.floor(this.position);
      const frac = this.position - i;
      const sample = samples[i] * (1 - frac) + samples[i + 1] * frac;
      out.push(Math.max(-32768, Math.min(32767, Math.round(sample * 32767))));
      this.position += this.ratio;
    }
    // Keep one input sample as interpolation context across 128-frame blocks.
    const consumed = Math.min(Math.floor(this.position), samples.length - 1);
    if (consumed > 0) {
      this.pending = samples.slice(Math.min(consumed, samples.length));
      this.position -= consumed;
    } else this.pending = samples;
    for (const sample of out) {
      this.outputChunk[this.outputLength++] = sample;
      if (this.outputLength === this.chunkSize) {
        const pcm = this.outputChunk;
        this.outputChunk = new Int16Array(this.chunkSize);
        this.outputLength = 0;
        this.port.postMessage(pcm.buffer, [pcm.buffer]);
      }
    }
    return true;
  }
}
registerProcessor('pcm16-downsampler', PCM16Downsampler);
