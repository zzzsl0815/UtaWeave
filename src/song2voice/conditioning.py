"""Numerical safety checks for VR conditions; these do not certify singing quality."""
import math

NOTE_UNITS={
    '<NOTE_32>':.125,'<NOTE_DOT_32>':.1875,'<NOTE_16>':.25,'<NOTE_DOT_16>':.375,
    '<NOTE_8>':.5,'<NOTE_DOT_8>':.75,'<NOTE_4>':1.,'<NOTE_DOT_4>':1.5,
    '<NOTE_2>':2.,'<NOTE_DOT_2>':3.,'<NOTE_1>':4.,'<NOTE_DOT_1>':6.,
}


def conditioning_bpm(bpm):
    """Use VR's integer 1..255 vocabulary without a silent 120 BPM fallback."""
    if not math.isfinite(bpm) or bpm<=0:
        raise ValueError('BPM must be finite and positive')
    while bpm>255:bpm/=2
    while bpm<1:bpm*=2
    return max(1,min(255,round(bpm)))


def compiled_duration(entry):
    bpm=entry['bpm']
    if bpm!=int(bpm) or not 1<=bpm<=255:
        raise ValueError('Compiled VR BPM must be an integer from 1 to 255')
    seconds=sum(NOTE_UNITS[n] for n in entry['note'])*60/bpm
    if seconds>=23.5:
        raise ValueError(f"{entry.get('item_name','chunk')}: VR 条件时长 {seconds:.2f} 秒超过短句上限，请检查节拍或切分")
    return seconds
