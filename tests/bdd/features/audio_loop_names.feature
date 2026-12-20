Feature: Loop-named sounds import with looping enabled (#312)
  As a game developer importing sounds
  I want sounds whose names end in loop to default to looping
  So that ambient and continuous sounds loop without manual runtime duplication

  Scenario: EngineLoop SFX imports looping by default (AC1)
    Given a Godot project with no audio.json entry for EngineLoop
    When EngineLoop is imported as sfx with no loop argument
    Then EngineLoop imports with edit/loop_mode=2, looping true, and audio.json stores loop true

  Scenario: Suffix matching is case-insensitive and suffix-only (AC2)
    Given names FireLoop, crowd_loop, SIRENLOOP, Loophole, and LoopStart
    When loop resolution checks each name with no explicit flag or stored entry
    Then FireLoop, crowd_loop, and SIRENLOOP loop while Loophole and LoopStart do not

  Scenario: Explicit loop=false and stored loop=false override the name (AC3)
    Given a Godot project with a tone WAV
    When EngineLoop is imported with loop false and then re-imported with no loop argument
    Then both imports leave looping false

  Scenario: Convert derives loop per sound from audio.json, name suffix, and folder default (AC4)
    Given SourceArt/Audio has SFX EngineLoop.wav, Click.wav, and Music Theme.wav
    When convert resolves the audio plan
    Then EngineLoop loops, Click does not loop, and Theme loops

  Scenario: generate-audio skill instructs naming and flagging loop sounds (AC6)
    Given skills/generate-audio/SKILL.md
    When a reader checks the import step
    Then it instructs passing loop true for briefs or names ending in Loop
