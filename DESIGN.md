---
name: LocalLead AI
description: A lead travels a line, and every fact about it is a stop.
colors:
  navy: "#10224a"
  line-red: "#d7263d"
  signal-yellow: "#ffc400"
  track-grey: "#c5ccd8"
  platform-grey: "#eef1f4"
  panel-white: "#ffffff"
  ink: "#111a2b"
  muted-ink: "#4d586e"
  muted-fill: "#e6eaf0"
  secondary-fill: "#e3e9f4"
  accent-wash: "#eaf0ff"
  excerpt-yellow: "#fff3c4"
  border: "#d5dbe4"
  field-border: "#9aa4b8"
  focus-blue: "#2f55b5"
  destructive: "#b3142b"
typography:
  display:
    fontFamily: "Overpass, sans-serif"
    fontSize: "3rem"
    fontWeight: 900
    lineHeight: 1
  headline:
    fontFamily: "Overpass, sans-serif"
    fontSize: "1.875rem"
    fontWeight: 800
    lineHeight: 1.2
  title:
    fontFamily: "Overpass, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 800
    lineHeight: 1.4
  body:
    fontFamily: "Overpass, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.43
  label:
    fontFamily: "Overpass, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 500
    lineHeight: 1
  station:
    fontFamily: "Overpass, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 600
rounded:
  md: "4.8px"
  lg: "6px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
components:
  button-primary:
    backgroundColor: "{colors.signal-yellow}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: "0 10px"
    height: "32px"
  button-outline:
    backgroundColor: "{colors.platform-grey}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: "0 10px"
    height: "32px"
  button-outline-hover:
    backgroundColor: "{colors.muted-fill}"
  input:
    backgroundColor: "{colors.panel-white}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: "4px 10px"
    height: "32px"
  select:
    backgroundColor: "{colors.panel-white}"
    rounded: "{rounded.md}"
    padding: "0 8px"
    height: "36px"
  panel:
    backgroundColor: "{colors.panel-white}"
    rounded: "{rounded.lg}"
    padding: "16px 20px"
  top-bar:
    backgroundColor: "{colors.navy}"
    textColor: "{colors.panel-white}"
---

# Design System: LocalLead AI

## Overview

**Creative North Star: "The Metro Map"**

A lead travels a line and each fact about it is a stop. The interface borrows the grammar of a transit map: a navy top bar, a red travelled line, round stations, and line styles that say how sure each thing is. It is not the grey admin template.

The screens are for working: a freelancer or small agency reads evidence and decides what to do next. White panels sit flat on cool grey, type is one signage-style family with heavy headings, and yellow is kept for the action to take.

**Key Characteristics:**
- One navy bar across the top; everything below is white panels on cool grey.
- Progress and evidence are drawn as stations on a line.
- Certainty is carried by marker fill and line style, with a text label beside it.
- One family (Overpass), tabular figures everywhere.
- Flat surfaces, small corners.

## Colors

Signage colours: a navy field, one red line, one yellow signal, and cool greys around them.

### Primary
- **Signal Yellow** (#ffc400): the primary button, the current station's fill, the underline of the current page in the top bar, and text selection. Text on it is Ink.

### Secondary
- **Navy** (#10224a): the top bar, evidence stops and their line, the score dot in the lead list, and the text caret.
- **Line Red** (#d7263d): the travelled part of the progress line, the ring of reached and current stations, the marker of an occupied board column, and a conflicting fact.

### Neutral
- **Platform Grey** (#eef1f4): page background and the outline button's fill.
- **Panel White** (#ffffff): panels, fields, station centres.
- **Ink** (#111a2b): body text.
- **Muted Ink** (#4d586e): metadata, table heads, stations not yet reached, missing facts.
- **Track Grey** (#c5ccd8): untravelled line, empty stations, outdated facts, scrollbar thumb.
- **Muted Fill** (#e6eaf0): board columns and hover on outline and ghost buttons.
- **Accent Wash** (#eaf0ff): hovered and last-opened lead rows, hovered and open score reasons.
- **Secondary Fill** (#e3e9f4): defined for the secondary button variant.
- **Border** (#d5dbe4) and **Field Border** (#9aa4b8): hairlines, and input and textarea edges.
- **Excerpt Yellow** (#fff3c4): behind a quoted excerpt from a source.
- **Focus Blue** (#2f55b5): focus rings.
- **Destructive** (#b3142b): error messages and the cancel button.

### Named Rules
**The Red Is The Line Rule.** Line Red draws the route and a fact that conflicts with it. It is not a button or a decoration colour.

**The Yellow Means Here Or Go Rule.** Signal Yellow marks where the person is or what they can do next.

## Typography

**Display and Body Font:** Overpass (with sans-serif), loaded once in the root layout.

**Character:** a road-sign grotesque that stays readable small and turns emphatic at 800 and 900. Figures are tabular on the whole page.

### Hierarchy
- **Display** (900, 3rem, 1): the lead's score. Dashboard figures use 900 at 1.875rem.
- **Headline** (800, 1.875rem): the page title.
- **Title** (800, 1.25rem): section and panel headings.
- **Body** (400, 0.875rem): panel text, evidence metadata, notes. An evidence claim is 700 at 1rem.
- **Label** (500, 0.875rem): field labels and buttons.
- **Station** (600, 0.8125rem): station names on the progress line.

The product name in the top bar is 900 at 1.125rem.

## Layout

A centred column up to 72rem (max-w-6xl) with 16px padding and 24px between blocks. The top bar uses the same width. Pages that pair a list with forms use two columns from 1024px, the list flexible and the forms 22rem or 26rem. Lead detail pairs score reasons with all evidence from 768px. The board is one column, two from 640px, five from 1024px. Inside panels the gap is 8px or 12px. Below 640px the top bar wraps; the progress line and tables scroll sideways, and the progress line opens at the current station.

## Elevation & Depth

Flat. Depth comes from white panels on Platform Grey, and a panel inside a panel gets a 1px Border and 12px padding.

### Shadow Vocabulary
- **Current station** (`box-shadow: 0 2px 8px rgb(215 38 61 / 0.45)`): the one marker where the lead is now.

### Named Rules
**The One Raised Stop Rule.** Only the current station casts a shadow.

## Shapes

Small corners: 6px on panels, buttons and inputs, 4.8px on selects, rows of reasons, board columns and notes. Circles are reserved for stations, stops, column markers and score dots. Station rings are 5px thick on a 1.25rem circle; evidence stop rings are 4px on 1.125rem.

## Components

### Buttons
Compact and plain; the yellow one is the next step.
- **Primary:** Signal Yellow with Ink text, 32px high, 6px corners; hover fades to 80 percent.
- **Outline:** Border hairline on Platform Grey; hover fills Muted Fill. Used for the second choice.
- **Destructive:** Destructive text on a 10 percent tint of it.
- **Ghost:** used on the top bar in white, hover a 15 percent white wash.
- **Small:** 28px high. **States:** 3px Focus Blue ring at half strength, 1px press down, disabled at half opacity.

### Inputs and selects
White with a visible edge, label always above. Inputs and textareas use Field Border; selects use Border and are 36px high. Focus turns the edge Focus Blue with a ring. Errors are a line of Destructive text announced as an alert.

### Panels
White, 6px corners, 16px by 20px padding, no border and no shadow unless nested.

### Navigation
Navy bar, product name then plain page links. Each link has a 4px bottom border: Signal Yellow and bold for the current page, half-white on hover, white focus outline.

### Lead table
Rows with a hairline between them. Before each name a navy dot whose size grows with the score, or a dashed hollow circle when there is no score. The score is right-aligned at 800, 1.125rem. The last-opened lead stays bold on Accent Wash.

### Progress line (signature)
Stations joined by a 0.45rem track. Reached stations have Line Red rings and the track between them is red. The current station is filled Signal Yellow with the red ring and shadow. Stations ahead are Track Grey with Muted Ink names. A lost lead shows a two-station line, New to Lost.

### Evidence stops (signature)
Each fact is a stop on a vertical 0.3rem line.

| Kind | Marker | Line leading into it |
| --- | --- | --- |
| Observed (default) | solid Navy | solid Navy |
| Inference | Navy ring, white centre | dashed Navy |
| Missing | 3px dashed Muted Ink ring | dotted Track Grey |
| Conflicting | solid Line Red | solid Navy |
| Outdated | solid Track Grey | solid Navy |

Each stop reads metadata, claim, quoted excerpt on Excerpt Yellow, then source.

### Board column
Muted Fill column headed by a small ring, Line Red when the column has leads and Track Grey when empty. Cards are white with a Border hairline.

## Do's and Don'ts

### Do:
- **Do** show sequence and certainty with the station and line vocabulary.
- **Do** keep the text label beside every marker so colour and line style are never the only signal.
- **Do** show a gap as a missing stop, never as if it were proof.
- **Do** keep tabular figures and give scores the heaviest weight.

### Don't:
- **Don't** drift back into the grey admin template.
- **Don't** use Line Red for actions; actions are Signal Yellow.
- **Don't** add shadows to panels.
- **Don't** set Signal Yellow as text on white.
