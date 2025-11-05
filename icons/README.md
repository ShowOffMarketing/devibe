# Devibe Icons

This folder contains the icons for Devibe.

## Icon Files

### Menu Bar Icons
- `menubar-icon.png` - 16x16px (standard resolution)
- `menubar-icon@2x.png` - 32x32px (Retina display)

These icons appear in the macOS menu bar. They should be:
- Simple, monochrome (black or white)
- Template images (macOS will automatically invert for light/dark mode)
- Square aspect ratio
- PNG format with transparency

### App Icon
- `app-icon.icns` - macOS app icon file

This is the icon that appears in Finder, Applications folder, and Dock.

## Creating Your Own Icons

### Option 1: Use a Design Tool
1. Create your menu bar icon in Figma, Sketch, or Photoshop
2. Export as PNG:
   - 16x16px for `menubar-icon.png`
   - 32x32px for `menubar-icon@2x.png`
3. Make it monochrome (black on transparent background)

### Option 2: Use SF Symbols (Mac Built-in)
1. Open **SF Symbols** app (free from Apple)
2. Find an icon you like (e.g., "server.rack", "network", "antenna.radiowaves.left.and.right")
3. Export at 16px and 32px
4. Rename and place in this folder

### Option 3: Convert Image to .icns
To create the app icon (.icns):
1. Create a 1024x1024px PNG image
2. Run: `./create-app-icon.sh your-image.png`

## Recommended Icons

For a server monitoring app, try these SF Symbols:
- `server.rack`
- `network`
- `dot.radiowaves.left.and.right`
- `antenna.radiowaves.left.and.right`
- `chart.bar.fill`
- `gauge.high`

## Quick Icon Generator

Run `python generate_placeholder_icons.py` to create simple placeholder icons.
