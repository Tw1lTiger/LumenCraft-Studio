"""F9: verify isolation, camera conversion and failure detection without Java."""
from pathlib import Path
from tempfile import TemporaryDirectory
import nbtlib as nbt
import playtest


def run():
    with TemporaryDirectory() as tmp:
        source=Path(tmp)/'Мир'
        players=source/'players/data'
        players.mkdir(parents=True)
        level=nbt.Compound(DataVersion=nbt.Int(5136),singleplayer_uuid=nbt.IntArray([0,0,0,1]))
        nbt.File({'Data':level}).save(source/'level.dat')
        owner=players/'00000000-0000-0000-0000-000000000001.dat'
        nbt.File({'Pos':nbt.List[nbt.Double]([1.,2.,3.])}).save(owner)
        before=owner.read_bytes()
        (source/'resources.zip').write_bytes(b'original')
        p=dict(world=str(source),bounds=[-10,0,20,-1,9,29],camera=[2,4,6,450,-10],dimension='the_end')
        root=Path(tmp)/'sandbox'
        playtest.prepare(root,p,lambda _:None)
        copy=root/'saves/LightTest'
        data=nbt.load(copy/'players/data'/owner.name)
        assert list(data['Rotation'])==[-90.,10.] and list(data['Pos'])==[-8.,2.38,26.]
        assert data['Dimension']=='minecraft:the_end' and data['playerGameType']==3
        assert 'post_effects' not in data
        assert owner.read_bytes()==before and not (copy/'resources.zip').exists()
    log='Reloading ResourceManager: vanilla, file/Scene.zip\nLightTest joined the game\n'
    assert 'пройдена' not in playtest.diagnose(log,0)
    log+='Stopping!\n'
    assert 'пройдена' in playtest.diagnose(log,0)
    for failure in ('VK_ERROR_DEVICE_LOST','Failed to compile shader','Reloading ResourceManager: vanilla',
                    'Resource reload failed'):
        assert 'пройдена' not in playtest.diagnose(log+failure,0)
    assert 'пройдена' not in playtest.diagnose(log,1)
    assert 'пройдена' not in playtest.diagnose('',0)
    print('PASS: disposable world, camera, dimension, GPU loss, shader errors, fallback, abnormal exit')


if __name__=='__main__':run()
