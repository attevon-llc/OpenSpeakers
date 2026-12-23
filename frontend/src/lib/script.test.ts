import { describe, expect, it } from 'vitest';
import { move, parseScript, removeSpeaker, rotate, scriptText } from './script';

describe('parseScript', () => {
  it('maps names to speakers in the order they first speak', () => {
    const script = parseScript('Ada: Hi.\nand again\nBob: Yo.\nAda: Bye.', 4);
    expect(script.turns).toEqual([
      { speaker: 0, text: 'Hi.\nand again' },
      { speaker: 1, text: 'Yo.' },
      { speaker: 0, text: 'Bye.' },
    ]);
    expect(script.speakers).toBe(2);
  });

  it('reads Dia tags inline and VibeVoice lines', () => {
    const turns = [
      { speaker: 0, text: 'Hi' },
      { speaker: 1, text: 'Hello' },
    ];
    expect(parseScript('[S1] Hi [S2] Hello', 4).turns).toEqual(turns);
    expect(parseScript('Speaker 0: Hi\nSpeaker 1: Hello', 4).turns).toEqual(turns);
  });

  it('takes unlabelled paragraphs as turns of the first speaker', () => {
    expect(parseScript(' One.\n\nTwo, see: this. \n', 4)).toEqual({
      turns: [
        { speaker: 0, text: 'One.' },
        { speaker: 0, text: 'Two, see: this.' },
      ],
      speakers: 1,
    });
  });

  it('refuses more names than there are speakers', () => {
    expect(() => parseScript('A: 1\nB: 2\nC: 3', 2)).toThrow('3 speakers; the limit is 2');
  });
});

describe('rotate', () => {
  it('deals paragraphs to the speakers in turn', () => {
    const turns = [
      { speaker: 0, text: 'a\n\nb\n\nc' },
      { speaker: 0, text: 'd' },
    ];
    expect(rotate(turns, 3).map((t) => [t.speaker, t.text])).toEqual([
      [0, 'a'],
      [1, 'b'],
      [2, 'c'],
      [0, 'd'],
    ]);
  });
});

describe('editing', () => {
  it('moves a turn and ignores a move past the end', () => {
    expect(move([1, 2, 3], 2, -1)).toEqual([1, 3, 2]);
    expect(move([1, 2, 3], 2, 1)).toEqual([1, 2, 3]);
  });

  it('hands a removed speaker’s turns to the first and renumbers the rest', () => {
    const turns = [0, 1, 2].map((speaker) => ({ speaker, text: 'x' }));
    expect(removeSpeaker(turns, 1).map((t) => t.speaker)).toEqual([0, 0, 1]);
  });

  it('counts only what will be spoken', () => {
    expect(
      scriptText([
        { speaker: 0, text: ' ab ' },
        { speaker: 1, text: '  ' },
      ])
    ).toBe('ab');
  });
});
