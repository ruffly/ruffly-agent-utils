# ruffly-google-slides

Google Slides CLI for presentation management with JSON output.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Configuration

Complete OAuth flow to authenticate:

```bash
ruffly-google-slides auth login
```

This stores tokens in your keychain.

## Auth Type

This utility uses **user** auth type (personal Google account stored in keychain).

## Commands

### Authentication

```bash
# Login (OAuth flow)
ruffly-google-slides auth login

# Check status
ruffly-google-slides auth status
```

### Presentations

```bash
# List presentations
ruffly-google-slides presentations list
ruffly-google-slides presentations list --limit 50

# Get presentation details
ruffly-google-slides presentations get PRESENTATION_ID

# Create presentation
ruffly-google-slides presentations create "New Presentation"

# Share presentation
ruffly-google-slides presentations share PRESENTATION_ID user@example.com
ruffly-google-slides presentations share PRESENTATION_ID user@example.com --role writer
```

### Slides

```bash
# List slides
ruffly-google-slides slides list PRESENTATION_ID

# Add blank slide
ruffly-google-slides slides add PRESENTATION_ID

# Add slide with layout
ruffly-google-slides slides add PRESENTATION_ID --layout TITLE_AND_BODY
ruffly-google-slides slides add PRESENTATION_ID --layout BLANK

# Populate slide content
ruffly-google-slides slides populate PRESENTATION_ID 0 --title "Welcome"
ruffly-google-slides slides populate PRESENTATION_ID 0 --title "Agenda" --body "• Item 1\n• Item 2"

# Move slide
ruffly-google-slides slides move PRESENTATION_ID 3 --to 0

# Delete slide
ruffly-google-slides slides delete PRESENTATION_ID 2 --force --confirm

# Duplicate slide
ruffly-google-slides slides duplicate PRESENTATION_ID 0
```

### Generate from Markdown

```bash
# Generate presentation from markdown
ruffly-google-slides generate from-markdown slides.md

# Markdown format:
# # Slide Title
#
# - Bullet point 1
# - Bullet point 2
#
# ---
#
# # Next Slide
```

### Tables

```bash
# Add table
ruffly-google-slides tables add PRESENTATION_ID 0 --data '[["A","B"],["C","D"]]'
ruffly-google-slides tables add PRESENTATION_ID 0 --rows 3 --cols 4
```

### Shapes

```bash
# Add shape
ruffly-google-slides shapes add PRESENTATION_ID 0 --type RECTANGLE
ruffly-google-slides shapes add PRESENTATION_ID 0 --type TEXT_BOX --text "Hello"

# List shapes on slide
ruffly-google-slides shapes list PRESENTATION_ID 0
```

### Images

```bash
# Add image from URL
ruffly-google-slides images add PRESENTATION_ID 0 --url "https://example.com/image.png"

# Add image from file (uploads to Drive first)
ruffly-google-slides images add PRESENTATION_ID 0 --file ./logo.png
```

### Charts

```bash
# Add chart linked to Google Sheets
ruffly-google-slides charts add PRESENTATION_ID 0 --spreadsheet-id SHEET_ID
ruffly-google-slides charts add PRESENTATION_ID 0 --spreadsheet-id SHEET_ID --chart-id 123
```

### Speaker Notes

```bash
# Get notes
ruffly-google-slides notes get PRESENTATION_ID 0

# Set notes
ruffly-google-slides notes set PRESENTATION_ID 0 "Speaker notes here"

# Clear notes
ruffly-google-slides notes clear PRESENTATION_ID 0 --confirm
```

### Comments

```bash
# List comments
ruffly-google-slides comments list PRESENTATION_ID

# Add comment
ruffly-google-slides comments add PRESENTATION_ID "Review this section"

# Delete comment
ruffly-google-slides comments delete PRESENTATION_ID COMMENT_ID --confirm
```

### Templates

```bash
# Create from template with variable substitution
ruffly-google-slides template create TEMPLATE_ID --vars '{"name":"John","company":"Acme"}'

# Variables in template should be formatted as {{variable_name}}
```

### Text Operations

```bash
# Extract all text
ruffly-google-slides text extract PRESENTATION_ID

# Find and replace
ruffly-google-slides text replace PRESENTATION_ID "old" "new"
ruffly-google-slides text replace PRESENTATION_ID "2023" "2024"
```

### Export

```bash
# Export to PDF
ruffly-google-slides export pdf PRESENTATION_ID output.pdf

# Export to PowerPoint
ruffly-google-slides export pptx PRESENTATION_ID output.pptx

# Export slide as image
ruffly-google-slides export png PRESENTATION_ID slide.png --slide 0
```

### Audit

```bash
# View audit log
ruffly-google-slides audit list --days 7
ruffly-google-slides audit stats
```

## Output Format

All commands output JSON:

```json
{
  "presentationId": "abc123",
  "title": "Q4 Report",
  "slides": [
    {
      "objectId": "slide1",
      "pageType": "SLIDE"
    }
  ]
}
```
