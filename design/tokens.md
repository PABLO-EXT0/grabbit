# Grabbit design tokens: River

Ink on white paper by day, lit water on deep ink by night. `tokens.json` holds the values; `grabbit/app/theme.py` uses the same ones and a test keeps them alike.

## Colours

| Token | Day | Night |
|---|---|---|
| bg | `#FFFFFF` | `#0B0B1C` |
| surface | `#F3F3F8` | `#161630` |
| elevated | `#E6E6EF` | `#24243F` |
| border | `#C6C6D6` | `#4A4A70` |
| text | `#14142B` | `#F4F3FF` |
| muted | `#5A5A72` | `#A9A8C6` |
| accent | `#2547F4` | `#7F97FF` |
| accentHover | `#1428C4` | `#A3B4FF` |
| accentSoft | `#DDE3FF` | `#232B5E` |
| onAccent | `#FFFFFF` | `#0B0B1C` |
| accentInk | `#2547F4` | `#A3B4FF` |
| success | `#00674D` | `#5CCBA8` |
| danger | `#C4122F` | `#FF8593` |
| warning | `#7A4A00` | `#FFC95C` |
| paper | `#1C1C3A` | `#24243F` |
| onPaper | `#FFFFFF` | `#F4F3FF` |
| veil | `rgba(20, 20, 43, 18)` | `rgba(244, 243, 255, 26)` |
| veilHover | `rgba(20, 20, 43, 32)` | `rgba(244, 243, 255, 46)` |
| main | `#14142B` | `#F4F3FF` |
| onMain | `#FFFFFF` | `#0B0B1C` |
| mainHover | `#33335C` | `#FFFFFF` |
| pool | `#34345E` | `#3B3B62` |
| faint | `#8E8EA6` | `#77769A` |

`faint` is only for what cannot be used just now.

## Site inks

One ink per site: FNV-1a (32 bit) of the lowercase host without a leading `www.`, modulo 8. The desktop and the Android app use the same table in the same order.

| Place | Name | Ink | Pale, light, full, deep |
|---|---|---|---|
| 0 | cobalt | `#2547F4` | `#C9D3FF` `#7F97FF` `#2547F4` `#1428C4` |
| 1 | coral | `#FF5A3C` | `#FFD2C4` `#FF9A7D` `#FF5A3C` `#DB2D2A` |
| 2 | marigold | `#FFB60A` | `#FFE7AE` `#FFD05C` `#FFB60A` `#EE8A00` |
| 3 | jade | `#00A37A` | `#BDEBDB` `#5CCBA8` `#00A37A` `#007A62` |
| 4 | plum | `#8A2BC2` | `#E3CBF4` `#B983E0` `#8A2BC2` `#601A97` |
| 5 | magenta | `#E0218A` | `#FFC9E4` `#F583BE` `#E0218A` `#AB0F64` |
| 6 | sky | `#0093D6` | `#C6EBFF` `#6CCBF7` `#0093D6` `#0068A3` |
| 7 | moss | `#5E8C00` | `#DCEBB4` `#A3C44E` `#5E8C00` `#426400` |

## Contrast

Text needs 4.5:1 (WCAG AA).

| Pair | Day | Night |
|---|---:|---:|
| text on bg | 18.03 | 17.71 |
| muted on bg | 6.69 | 8.44 |
| accentInk on bg | 6.39 | 9.76 |
| success on bg | 6.89 | 9.79 |
| danger on bg | 6.04 | 8.37 |
| warning on bg | 7.48 | 12.76 |
| text on surface | 16.30 | 16.04 |
| muted on surface | 6.05 | 7.64 |
| success on surface | 6.23 | 8.86 |
| danger on surface | 5.46 | 7.58 |
| warning on surface | 6.76 | 11.55 |
| onMain on main | 18.03 | 17.71 |
| onAccent on accent | 6.39 | 7.20 |
| onPaper on paper | 16.45 | 13.66 |
| onPaper on pool | 11.67 | 9.61 |
