"""Shared local solids for catalog-specific geometry in both CAD engines."""

import math


def catalog_box_parts(profile: str, variant: str, length: float, width: float, height: float, thickness: float):
    origin = (0.0, 0.0, 0.0)
    if profile in {"rectangular_prism", "aviation_apron_slab", "sports_pitch_slab", "blast_shield_wall"}:
        return [((length, width, height), origin)]
    if profile == "rail_station_platform":
        return [((length, width, height * 0.96), (0.0, 0.0, -height * 0.02)),
                *[((length, width * 0.05, height * 0.04), (0.0, side * width * 0.43, height * 0.48))
                  for side in (-1, 1)]]
    if profile == "tunnel_cut_cover_box":
        if thickness <= 0 or 2 * thickness >= min(width, height):
            raise ValueError("Cut-and-cover wall thickness leaves no opening")
        full_slabs = [((length, width, thickness), (0.0, 0.0, side * (height - thickness) / 2)) for side in (-1, 1)]
        sides = [side * (width - thickness) / 2 for side in (-1, 1)]
        if "TWIN" in variant:
            sides.append(0.0)
        return full_slabs + [((length, thickness, height - 2 * thickness), (0.0, offset, 0.0)) for offset in sides]
    if profile == "hyd_stilling_basin":
        wall = height * 0.25
        parts = [((length, width, wall), (0.0, 0.0, (wall - height) / 2))]
        parts.extend(((length, wall, height - wall), (0.0, side * (width - wall) / 2, wall / 2)) for side in (-1, 1))
        parts.extend(((0.09 * length, 0.12 * width, 0.3 * height), (0.15 * length, i * 0.2 * width, -0.1 * height))
                     for i in (-1, 0, 1))
        return parts
    if profile == "stepped_seating_tier":
        return [((length, width / 4, height * (index + 1) / 4),
                 (0.0, (index - 1.5) * width / 4, -height / 2 + height * (index + 1) / 8)) for index in range(4)]
    return []


def wind_blade_sections(length: float, root_chord: float, tip_chord: float):
    sections = []
    for span in range(9):
        u = span / 8
        chord = root_chord + (tip_chord - root_chord) * u
        thickness = chord * (0.28 - 0.16 * u)
        twist = 0.25 * (1 - u)
        cos_twist, sin_twist = math.cos(twist), math.sin(twist)
        ring = []
        for index in range(12):
            angle = index * math.tau / 12
            chord_position = 0.5 * (1 - math.cos(angle)) - 0.35
            x = chord_position * chord
            y = math.sin(angle) * thickness * (1.2 - chord_position * 0.7)
            ring.append((x * cos_twist - y * sin_twist,
                         x * sin_twist + y * cos_twist + 0.08 * length * u * u, u * length))
        sections.append(ring)
    return sections
