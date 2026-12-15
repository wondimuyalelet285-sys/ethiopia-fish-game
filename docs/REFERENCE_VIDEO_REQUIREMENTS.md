# Reference-video gameplay and visual requirements

## Source reviewed

The user-provided reference clip is 36.3 seconds long and shows a physical tabletop Fish Arcade cabinet. This document records only what is visibly supported by the clip and separates implementation decisions that still need confirmation.

## Visible in the reference video

- A large horizontal rectangular display is embedded in a waist-height arcade table.
- The display shows a colorful underwater scene with reef/sea-floor decoration and many moving fish and other sea creatures.
- Bright, colored, illuminated physical buttons are distributed around the table perimeter, suggesting multiple player control positions.
- The cabinet has a dark tabletop border and a substantial base; the display is the central play surface.
- The camera shows the same table from multiple sides and distances.

## Telegram Mini App adaptation

The digital version should preserve the core tabletop arcade presentation while adapting controls to touch screens:

- A landscape-oriented shared underwater playfield should be the primary visual focus where the device permits; on portrait phones, use a responsive layout without reducing the playfield to a small card.
- Render a continuously animated underwater environment with reef/sea-floor scenery and multiple fish/sea creatures moving across the playfield.
- Provide prominent, colorful virtual control buttons around the playfield, visually inspired by the illuminated physical controls on the cabinet.
- Support multiple authenticated Telegram players in one logical shared world. The display may filter distant activity for performance, but it must not create isolated matches.
- Provide responsive touch controls and accessible sizing for phones.

## Details not established by the clip

The clip does not clearly establish the exact shot mechanics, aiming method, weapon types, fish point values, reward rules, player count limit, or whether each physical button maps to a cannon, direction, or player seat. Do not invent these as video facts. Retain previously agreed game rules only where the project owner has explicitly confirmed them, and ask for clarification before changing uncertain gameplay.

## Engineering requirements

- All fish positions, hit validation, shot costs, target health, and rewards must be authoritative server-side state.
- Shared world events must be synchronized for all players.
- Use scalable realtime connections and server-side simulation partitioning while maintaining one logical public world.
- Keep the existing virtual-coin-only mode. Do not enable deposits, withdrawals, paid entry, or cash-equivalent rewards until legal and payment approvals are confirmed.
- Do not claim support for 100,000 simultaneous players until the complete shared-world workload passes repeatable production-equivalent load and failure tests.

## Acceptance review

Before implementation is called video-faithful, compare a working Mini App build against the clip for:
1. Large horizontal tabletop-like playfield.
2. Rich underwater reef environment.
3. Multiple animated fish and sea creatures.
4. Bright colored virtual arcade controls around the playfield.
5. Multi-player activity in one shared world.
6. Phone-responsive controls and legibility.
