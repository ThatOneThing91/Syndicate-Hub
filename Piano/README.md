# Syndicate Hub piano player

Added in **v6.83** at the bottom of **Misc. → Piano**.

## Use

1. Select one of the ten songs in **Piano song**.
2. Press **Play**. When already seated at a piano, playback begins after its sound is ready. Otherwise the player displays a waiting message and starts when you sit at a `PianoSeat`.
3. Stand up or press **Stop** to stop playback. Sitting again does not restart it until you press Play.

The player card shows the piece, arrangement description, elapsed time, total time, and progress. During playback the Play button becomes **Restart**. Selecting another song stops the current performance; selecting while waiting changes the queued song. The selected song is remembered across hub re-execution in the same session, but playback is never automatically enabled.

## Included repertoire

Lengths include the ending release time and are rounded to the nearest second.

| Song | Composer | Length | Selection |
| --- | --- | ---: | --- |
| Für Elise | Ludwig van Beethoven | 0:57 | expanded main themes in F minor |
| Moonlight Sonata | Ludwig van Beethoven | 0:58 | opening theme reprise, arranged |
| Clair de Lune | Claude Debussy | 0:59 | opening 14-bar excerpt |
| Prelude in C Major | Johann Sebastian Bach | 1:59 | BWV 846, complete prelude |
| Gymnopédie No. 1 | Erik Satie | 1:59 | abridged arrangement in F |
| Prelude in E Minor | Frédéric Chopin | 2:15 | Op. 28 No. 4, piano arrangement |
| The Entertainer | Scott Joplin | 0:55 | introduction and opening strain |
| Maple Leaf Rag | Scott Joplin | 0:48 | opening strain, repeated |
| Turkish March | Wolfgang Amadeus Mozart | 1:16 | Rondo alla Turca, opening sections |
| Träumerei | Robert Schumann | 1:53 | Op. 15 No. 7, abridged |

## Playback and cleanup

- Both melody and accompaniment use the game's native piano-note protocol and piano sample. Visible notes flash on the native keyboard without changing its octave setting.
- Auto NPC Quests waits while piano playback is queued, loading, or playing. Its previous visit is cancelled before piano playback is armed. The block is released on Stop, completion, standing, or error.
- Standing, character reset, a removed piano, hub close, and re-execution cancel owned playback. Repeated Play replaces the previous run.
- There is no playback clock or repeated note traffic while idle or waiting for a seat. Audio loading has an eight-second timeout and a visible retry message.
- Timing uses absolute timestamps. Following a long frame stall, stale notes are skipped instead of being sent together in a catch-up burst.
- Performance Mode disables the piano-key flash effects while retaining music. The local player limits simultaneous owned sound objects and updates the player display five times per second.

## Arrangement limits

These are score-based arrangements for the supplied PianoClient, whose playable range is **C2–C6**. Complete short works and arranged excerpts are identified separately below. Where needed, whole passages are transposed or redundant octave doublings are removed while preserving melody and harmony.

The supplied protocol exposes note attacks but no velocity, note-off, or sustain-pedal controls. Timing, chords, and phrasing are retained; a concert piano's dynamics and exact held-note lengths cannot be reproduced through this interface. Stop silences local owned sounds and stops new note sends; notes already received by other clients may finish their natural decay.

## Score sources and credits

The linked Mutopia editions identify their copyright status as **Public Domain**. The implementation adapts their score/MIDI data, not audio recordings. Source edition, typesetting credits, and changes are recorded here for each selection.

### Für Elise

[Mutopia score and MIDI](https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=931) · Ludwig van Beethoven

Source edition: Breitkopf & Härtel, 1888. Typesetting/maintenance: Stelios Samelis.

Opening themes with their repeats restored, ending on the A-section cadence. The complete selection is transposed down four semitones to F minor, preserving both hands and every interval within C2–C6.

### Moonlight Sonata

[Mutopia score and MIDI](https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=2101) · Ludwig van Beethoven

Source edition: Madrid: Ildefonso Alier, undated, plate 5754; guitar duo arranged by F. Tárrega and J. J. Olson. Typesetting/maintenance: Jeffrey Olson.

Opening nine bars plus a reprise of bars 5–9, adapted from the public-domain Tárrega/Olson guitar-duo reduction. D minor is transposed back to C-sharp minor; the melody voice is restored one octave above the triplets. One playable low bass octave is restored in the introduction. This is a piano adaptation, not the original complete movement.

### Clair de Lune

[Mutopia score and MIDI](https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=1778) · Claude Debussy

Source edition: E. Fromont, 1905. Typesetting/maintenance: Keith OHara.

The opening 14 bars, ending before the Tempo rubato section. Both hands, rests and original D-flat major pitches are retained. Tied notes have a single onset; the game cannot reproduce pedal or dynamics.

### Prelude in C Major

[Mutopia score and MIDI](https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=5) · Johann Sebastian Bach

Source edition: Unidentified source edition; Mutopia BWV 846 engraving. Typesetting/maintenance: Tobias Erbsland; entered by Shay Rojansky; edited by Han-Wen Nienhuys; version update by Javier Ruiz-Alma.

Complete 35-bar prelude, both hands in the original C major. Quarter-note tempo is set to 72 for a flowing performance. Final chord placement and release time are retained.

### Gymnopédie No. 1

[Mutopia score and MIDI](https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=37) · Erik Satie

Source edition: Dover Edition. Typesetting/maintenance: Evin Robertson.

The main 31-bar section followed by the second ending; the repeat and first ending are omitted. The whole piece is transposed up three semitones so both hands fit C2–C6 without individual note folding.

### Prelude in E Minor

[Mutopia score and MIDI](https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=921) · Frédéric Chopin

Source edition: Peters, Herrmann Scholtz, 1900b. Typesetting/maintenance: Roland Goretzki.

The complete score timing, including the source tempo changes and ending rests, is retained. Four out-of-range low octave doublings are omitted; their playable upper-octave notes remain. At dense chord onsets, only redundant octave doublings are reduced.

### The Entertainer

[Mutopia score and MIDI](https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=263) · Scott Joplin

Source edition: Reproduction of the original 1902 edition. Typesetting/maintenance: Chris Sawer.

Introduction plus the repeated opening strain, ending at its tonic bass cadence before the next melody pickup. Both hands are transposed down four semitones to A-flat major. Out-of-range low octave doublings are omitted, with their in-range partners retained.

### Maple Leaf Rag

[Mutopia score and MIDI](https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=23) · Scott Joplin

Source edition: Reproduction of the original 1899 edition. Typesetting/maintenance: Chris Sawer.

The complete first strain twice at a relaxed ragtime tempo. The high right-hand phrase in beats 16–20 and its repeat in beats 48–52 is moved down one octave as a whole. Two isolated low A-flat bass notes are moved up one octave; no semitone clamping is used. Redundant octave doublings in chords are reduced only when required by the six-note onset limit.

### Turkish March

[Mutopia score and MIDI](https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=108) · Wolfgang Amadeus Mozart

Source edition: IMSLP source edition. Typesetting/maintenance: Rune Zedeler and Chris Sawer.

The first 128 quarter-note beats through the closing march cadence. The entire excerpt is transposed down two semitones so the original melodic contours, accompaniment and ornaments fit C2–C6. Ends before the next opening-theme pickup.

### Träumerei

[Mutopia score and MIDI](https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=504) · Robert Schumann

Source edition: Leichte Stucke, 1900. Typesetting/maintenance: Ying-Chun Liu.

All score sections, with the opening repeat omitted as in the supplied MIDI. Source tempo changes and final ritardando are retained. The entire arrangement is transposed up two semitones so both hands fit C2–C6 without folded notes.

## Validation

The piano regression suite runs the actual integrated engine, UI callbacks, and score decoder against deterministic Roblox stand-ins. The final candidate passes **36 scenarios**, including a complete 60 FPS simulation of every arrangement: **4,383 notes**, **2,385 onsets**, and **838.18 seconds**. Every authored note is emitted exactly once locally and remotely in that simulation, with timing error within one frame.

The suite covers waiting and seat detection, stop/reset/unload, repeated Play, selection changes, cancellation during yielding setup, audio load failure/timeout, stale callbacks, note flashes and Performance Mode, NPC travel coordination, responsive card layout, song-data validation, and full cleanup.

Run against the repository's packaged build:

```bash
python3 tests/test_piano_player.py /path/to/luau
```

Release validation also compiles the protected wrapper and embedded chunks at optimization levels 0, 1, and 2 with both debug settings. Existing phone UI, NPC movement coordination, and NPC reply-progress checks passed.

**Live Roblox playback is not part of these automated tests.** Live sample sound quality, game-server acceptance, and playback heard by nearby players need in-game verification.
