/** Plays base64 PCM16 chunks as they arrive, after a short buffer. */
const BUFFER_SECONDS = 0.75;

export class StreamPlayer {
  // Construct inside a user gesture, or the browser keeps the context suspended.
  #ctx = new AudioContext();
  #pending: AudioBuffer[] = [];
  #pendingSeconds = 0;
  #next = 0;
  #started = false;
  #last: AudioBufferSourceNode | null = null;

  push(base64: string, sampleRate: number): void {
    const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
    const pcm = new Int16Array(bytes.buffer, 0, bytes.length >> 1);
    if (!pcm.length || this.#ctx.state === 'closed') return;
    const buffer = this.#ctx.createBuffer(1, pcm.length, sampleRate);
    buffer.getChannelData(0).set(Float32Array.from(pcm, (v) => v / 32768));
    if (this.#started) return this.#schedule(buffer);
    this.#pending.push(buffer);
    this.#pendingSeconds += buffer.duration;
    if (this.#pendingSeconds >= BUFFER_SECONDS) this.flush();
  }

  flush(): void {
    this.#started = true;
    for (const buffer of this.#pending) this.#schedule(buffer);
    this.#pending = [];
  }

  #schedule(buffer: AudioBuffer): void {
    const source = this.#ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(this.#ctx.destination);
    const at = Math.max(this.#ctx.currentTime + 0.02, this.#next);
    source.start(at);
    this.#next = at + buffer.duration;
    this.#last = source;
  }

  togglePause(): boolean {
    const pause = this.#ctx.state === 'running';
    void (pause ? this.#ctx.suspend() : this.#ctx.resume());
    return pause;
  }

  /** No more chunks: play what is left, then release the audio device. */
  finish(): void {
    this.flush();
    if (this.#last) this.#last.onended = () => this.stop();
    else this.stop();
  }

  stop(): void {
    if (this.#ctx.state !== 'closed') void this.#ctx.close();
  }
}
