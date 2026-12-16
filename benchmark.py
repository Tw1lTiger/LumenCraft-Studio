"""Measure complete preview frames including GPU readback for repeatable comparisons."""
from statistics import median
from time import perf_counter
from copy import deepcopy
import sys
from main import app,Studio,QTimer
import world
import lighting


def measure():
    view=studio.view
    p=studio.p
    lights=p['lights']
    try:
        print(view.ctx.info['GL_RENDERER'],view.width(),view.height(),flush=True)
        view.prepass=False
        original=view.grabFramebuffer()
        view.prepass=True
        assert original==view.grabFramebuffer(),'Depth prepass changed the image'
        for count in (4,16,64,128):
            p['lights']=[deepcopy(lights[i%len(lights)]) for i in range(count)]
            for i,l in enumerate(p['lights']):
                l['pos'][0]+=i*.015
                l['power']*=4/count
            for steps in (0,8,16):
                p['steps']=steps
                view.grabFramebuffer()
                times=[]
                for _ in range(5):
                    start=perf_counter()
                    frame=view.grabFramebuffer()
                    times.append((perf_counter()-start)*1000)
                    assert not frame.isNull() and view.ctx.error=='GL_NO_ERROR'
                print(f'{count} lights, {steps} steps: {median(times):.1f} ms',flush=True)
        application.exit(0)
    except Exception:
        application.exit(1)
        raise


if __name__=='__main__':
    application=app()
    studio=Studio()
    studio.view.setFixedSize(800,500)
    studio.show()
    studio.load(lighting.project(world.SAMPLE,world.BOUNDS,True))
    studio.job.finished.connect(lambda:QTimer.singleShot(250,measure))
    sys.exit(application.exec())
