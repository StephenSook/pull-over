# Prior art

Deaf and hard-of-hearing drivers can use visual cues to learn about an emergency vehicle. Several projects have explored how to add those cues.

## Siren detection in a car

Cerence introduced Emergency Vehicle Detection (EVD) in 2020. Cerence says it uses the car's microphones, removes music playback from the microphone signals, and reduces media volume when it detects a siren. It alerts the driver through the visual and audio infotainment system. [Cerence EVD announcement](https://investors.cerence.com/news-events/press-releases/detail/336/cerence-introduces-emergency-vehicle-detection-bringing-enhanced-safety-features-to-the-cerence-drive-portfolio)

In 2021 Cerence announced the Mercedes-Benz EQS as the first car to market with EVD. It integrated the warning into MBUX, the car's multimedia system. [Mercedes-Benz EQS announcement](https://investors.cerence.com/news-events/press-releases/detail/222/cerence-drives-enhanced-intelligence-including-new-electric-vehicle-use-cases-in-mbux-in-the-mercedes-benz-eqs)

## Visual alerts for Deaf drivers

The SafeDrive4Deaf study asked Deaf and hard-of-hearing drivers about emergency sounds. Its authors describe a device that would give visual and directional alerts. They call for pilot tests to check how well it works in real traffic. [SafeDrive4Deaf study](https://nafath.mada.org.qa/wp-content/uploads/2025/09/294_-SafeDrive4Deaf-A-Mixed-Methods-Study.pdf)

## When music masks an alert

QNX's TECHForum Korea 2024 deck on QNX Sound names a case on slide 15, "Scenario 4: ADAS Alert Inaudible due to Loud Music". It shows a warning from inside the car. Pull Over explores a different input: a recorded emergency siren. [QNX Sound presentation](https://images.blackberry.com/is/content/blackberry/blackberry-qnx-com/en/events/TECHForum-Korea-2024-QNXSound-DJLee.pdf)

Pull Over puts the detector and warning state in their own QNX processes. A dash or phone can show the state when it receives it. The bench tests record what happened when the test stopped the stereo process. Prototype, not for real-world use. [Architecture](ARCHITECTURE.md) · [Bench results](../evidence/prereg/README.md)
