# Design and validation notes

The overview answers: **How is my room? Why? What can I do?** An overall status precedes the three measured values, trends, and recording controls. Detail stays available without making the main screen a technical console.

The design follows the supplied [Apple design skill](https://github.com/dickwu/apple-design-skill): system typography, grouped surfaces, generous spacing, clear hierarchy, restrained colour, semantic navigation, and device-following appearance. Content cards remain opaque; only the web navigation uses a translucent material. Reduced-transparency and reduced-motion preferences are respected. The native app uses SwiftUI system components, Dynamic Type, VoiceOver labels, and native Charts.

Status always includes text and a symbol; colour alone never communicates the assessment. Web charts include an accessible title and numeric summary. Missing intervals break the trend line rather than implying a continuous reading. The immediate assessment evaluates all three measurements and never treats missing data as a good result.

Web controls are at least 44px high, including the segmented chart buttons. Keyboard focus is explicit. Narrow screens move navigation to a bottom bar with safe-area padding. `test_design.py` checks 24 actual CSS text/surface pairs across both colour schemes. All exceed 4.5:1; the minimum is **4.59:1** for white button text. Light secondary text on the neutral surface is 5.08:1; dark secondary text is 6.76:1 or higher. Hero status text ranges from 5.71:1 to 7.78:1. System-rendered native controls use semantic colours.

## Verification

- Python tests cover inclusive boundaries, each out-of-range measurement, 2,286 ppm with otherwise normal readings, malformed/nonfinite input, stale and disconnected states, recovery, recording persistence, demo exclusion, authentication, cross-origin rejection, and the existing study/model pipeline.
- Browser checks exercised good and high-CO₂ states, recording start/finish, saved recordings, settings, desktop and phone-sized layouts, and console errors.
- The native app has a shared Xcode scheme and a GitHub Actions simulator build. Physical-device networking, local-network permission, signing, large Dynamic Type, VoiceOver, and CSV sharing still need an actual iPhone/Mac validation pass.
- Real sensor accuracy and live USB operation were not revalidated as part of this UI change. The preview uses explicit demo data.

Local-network configuration follows [Apple's NSAllowsLocalNetworking documentation](https://developer.apple.com/documentation/bundleresources/information-property-list/nsapptransportsecurity/nsallowslocalnetworking) and [NSExceptionDomains](https://developer.apple.com/documentation/BundleResources/Information-Property-List/NSExceptionDomains). Private IPv4 CIDR exceptions support the laptop bridge on iOS 17+ without a global arbitrary-load exception.
