Feature: Verify ffmpeg supports libvorbis during onboarding and convert preflight

  @AC1
  Scenario: Onboarding rejects an ffmpeg without libvorbis
    Given a faked ffmpeg binary whose -encoders output omits libvorbis
    When onboarding runs the ffmpeg_binary step
    Then it fails with audio.encoder_missing naming libvorbis and ffmpeg-full remediation

  @AC2
  Scenario: Onboarding accepts an ffmpeg with libvorbis
    Given a faked ffmpeg binary whose -encoders output lists libvorbis
    When onboarding runs the ffmpeg_binary step
    Then it reports unchanged found at the ffmpeg path

  @AC3 @AC4
  Scenario: Convert preflight checks libvorbis when the project has music
    Given a project with a music track
    When convert preflight runs with an ffmpeg lacking libvorbis
    Then it fails with audio.encoder_missing before any write
    When convert preflight runs with an ffmpeg listing libvorbis
    Then preflight succeeds

  @AC5
  Scenario: Missing ffmpeg stays skipped in onboarding and allowed in convert preflight
    Given no ffmpeg binary on FFMPEG_BIN or PATH
    When onboarding runs the ffmpeg_binary step
    Then it reports skipped with the install remediation
    And convert preflight does not raise audio.encoder_missing
