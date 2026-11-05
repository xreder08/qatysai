from io import BytesIO
from types import SimpleNamespace
import numpy as np,pytest
from PIL import Image
from app.vision import Face,Vision,decode_frame


@pytest.mark.parametrize('shape,expected', [((1280,720),(960,544)),((720,1280),(544,960)),((800,800),(960,960))])
def test_rectangular_scrfd_decodes_anchors_in_source_coordinates(shape,expected):
    engine=object.__new__(Vision)
    engine.settings=SimpleNamespace(det_size=960,observe_score=.5,det_rectangular=True)
    engine.anchors={};engine.outputs=list(range(9));engine.det_input='input'
    class Detector:
        def run(self,outputs,inputs):
            ph,pw=inputs['input'].shape[2:];assert (ph,pw)==expected
            counts=[2*(ph//stride)*(pw//stride) for stride in (8,16,32)]
            result=[np.zeros((count,1),np.float32) for count in counts]+[np.full((count,4),2,np.float32) for count in counts]+[np.zeros((count,10),np.float32) for count in counts]
            # Anchor x=32,y=32, stride 8; decode should be independent of padding.
            index=2*(4*(pw//8)+4);result[0][index]=.99
            return result
    engine.det=Detector();faces=engine.detect(np.zeros((*shape,3),np.uint8))
    assert len(faces)==1
    scale=960/max(shape)
    np.testing.assert_allclose(faces[0].bbox,np.array([16,16,48,48])/scale,rtol=1e-5)
    assert len(engine.anchors)==3

def test_one_person_rule_ignores_only_small_background_faces():
    main=Face(np.array([0,0,100,100]),np.zeros((5,2)),.99)
    small=Face(np.array([120,0,159,39]),np.zeros((5,2)),.9)
    substantial=Face(np.array([120,0,160,40]),np.zeros((5,2)),.9)
    engine=object.__new__(Vision)
    engine.detect_all=lambda image:[main,small]
    engine.describe=lambda image,face:face
    engine.quality_reason=lambda face,enroll:''
    assert engine.enrollment_face(np.zeros((128,180,3))) is main
    engine.detect_all=lambda image:[main,substantial]
    with pytest.raises(ValueError,match='один человек'):engine.enrollment_face(np.zeros((128,180,3)))
    engine.detect_all=lambda image:[]
    with pytest.raises(ValueError,match='не найдено'):engine.enrollment_face(np.zeros((128,180,3)))

def test_exif_orientation_and_upload_validation():
    image=Image.new('RGB',(20,40));exif=Image.Exif();exif[274]=6
    stream=BytesIO();image.save(stream,format='JPEG',exif=exif)
    settings=SimpleNamespace(max_bytes=10000,max_width=3840)
    decoded=decode_frame(stream.getvalue(),settings)
    assert decoded.shape[:2]==(20,40)
    with pytest.raises(ValueError):decode_frame(b'not an image',settings)
    settings.max_bytes=5
    with pytest.raises(ValueError,match='большой'):decode_frame(stream.getvalue(),settings)

def test_strict_enrollment_and_soft_observation_quality():
    engine=object.__new__(Vision)
    engine.settings=SimpleNamespace(enroll_size=80,observe_size=50,enroll_score=.75,observe_score=.5,brightness=30,enroll_blur=35,observe_blur=8)
    face=Face(np.zeros(4),np.zeros((5,2)),.6,quality={'width_px':60,'det_score':.6,'blur':20,'brightness':100})
    assert engine.quality_reason(face)==''
    assert 'далеко' in engine.quality_reason(face,True)
    face.quality.update(width_px=100,det_score=.9,blur=40)
    assert engine.quality_reason(face,True)==''
    face.quality['brightness']=10
    assert 'темно' in engine.quality_reason(face,True)
