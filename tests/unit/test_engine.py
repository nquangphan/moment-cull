from pathlib import Path

import numpy as np
import pytest

from engine.grouping import group
from engine.metadata import capture,identity
from engine.sharpness import classify,combine,metrics
from engine.thumbnails import cache_key


def test_capture_time_offset_zero_padded_subseconds_and_fallback():
    result=capture(dict(DateTimeOriginal="2025:11:22 23:52:40",SubSecTimeOriginal="007",OffsetTimeOriginal="+07:00"),1)
    utc=capture(dict(DateTimeOriginal="2025:11:22 16:52:40.007Z"),1)
    assert utc["value"]==result["value"]
    assert result["precision"]==3
    assert result["offset"]=="+07:00"
    assert capture(dict(DateTimeOriginal="2025:11:22 16:52:40"),1)["domain"]=="camera"
    assert capture(dict(CreateDate="2025:11:22 16:52:40"),1)["value"] is None
    assert capture(dict(CreateDate="2025:11:22 16:52:40"),1,allow_create=True)["source"]=="CreateDate"
    assert capture({},99,allow_file=True)["value"]==99
    assert capture(dict(DateTimeOriginal="0000:00:00 00:00:00"),1)["domain"] is None


def test_group_boundary_manual_and_unknown():
    photos=[dict(id=id,capture_time=time,domain=domain) for id,time,domain in
            [('a',0,'utc'),('b',3_000_000,'utc'),('c',6_000_001,'utc'),('d',None,None)]]
    cast=lambda result:[[p["id"] for p in g] for g in result]
    assert cast(group(photos,3))==[['a','b'],['c'],['d']]
    assert cast(group(photos,3,['b'],[('b','c')]))==[['a'],['b','c'],['d']]
    mixed=[photos[0],photos[1]|dict(domain='camera')]
    assert cast(group(mixed,60))==[['a'],['b']]


def test_similarity_can_split_only_when_enabled():
    a=np.array([1,0],dtype='<f4').tobytes()
    b=np.array([0,1],dtype='<f4').tobytes()
    photos=[dict(id='a',capture_time=0,domain='utc',embedding=a),dict(id='b',capture_time=800000,domain='utc',embedding=b)]
    assert len(group(photos,3))==1
    assert len(group(photos,3,smart=True))==2


def test_normalization_and_safety_thresholds():
    assert combine({"global":{"score":10},"face":{"score":50}})==pytest.approx(40)
    assert classify(0,.5,100)=="review"
    assert classify(25,.85,18)=="review"
    assert classify(25,.85,100)=="blurry"
    assert classify(None,0,18,"unscanned")=="unscanned"
    assert classify(60,.46,66,reasons=["no_reliable_subject","low_confidence"])=="sharp"
    assert classify(60,.84,66)=="sharp"
    assert classify(60,.46,66,context_delta=-3)=="review"
    assert classify(60,.46,66,reasons=["missed_focus_suspected"])=="possible_blur"
    assert classify(65,.64,66,reasons=["multiple_subjects"])=="review"
    assert classify(65,.42,66,reasons=["low_resolution"])=="review"
    assert classify(43,.84,66,reasons=["eye_blur"])=="possible_blur"
    assert classify(43,.60,66,reasons=["eye_blur"])=="possible_blur"
    assert classify(43,.84,66,reasons=["eyes_closed"])=="review"
    for image in (np.zeros((100,100),dtype=np.uint8), np.random.default_rng(1).integers(0,255,(128,128),dtype=np.uint8)):
        assert 0<=metrics(image)["score"]<=100


def test_cache_key_and_file_identity(tmp_path):
    source=tmp_path/"img.jpg"
    source.write_bytes(b"one")
    first=identity(source,tmp_path)
    assert cache_key(first,640)!=cache_key(first,0)
    source.write_bytes(b"longer")
    assert cache_key(first,640)!=cache_key(identity(source,tmp_path),640)
    link=tmp_path/"link.jpg"
    link.symlink_to(source)
    with pytest.raises(ValueError):
        identity(link,tmp_path)
    with pytest.raises(ValueError):
        identity(tmp_path/"../bad.jpg",tmp_path)
