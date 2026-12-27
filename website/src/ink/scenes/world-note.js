import { mail } from './world-people.js'
import { nib } from './world-pen.js'
import { ease } from '../paths.js'

// A page in an envelope. The red pencil mark is the same one that got
// caught on the bridge. A letter on its regular round has no verdict.
export function message(p,x,y,since,open,tilt,size=.78){
  if(!open)return mail(p,x,y,size,tilt)
  const {C,shape,line}=p
  const inspect=since==null
  p.group(x,y,tilt,size*(1+open*.28),()=>{
    shape('M-12 -8 L0 '+(-8-9*open)+' L12 -8 12 8 -12 8Z',C.coral,1.39)
    p.group(0,-open*19,0,.59+open*.41,()=>{
      shape('M-15 -13 L15 -14 15 13 -15 13Z',C.white,1.76)
      // The striped funnel stays recognisable on a folded note.
      nib(p,[-9,6,-9,-5,-5,-5,-5,6],1.45,C.ink,C.cream)
      nib(p,[-9,-2,-5,-2,-5,1,-9,1],.71,C.ink,C.ink)
      nib(p,[-12,6,-2,6,-4,9,-10,9,-12,6],1.26,C.ink,C.gold)
      line([6,8,6,-9,2,-4,6,-9,10,-4],2.08,'#ee391f')
      line([2,4,6,9,10,4],2.08,'#ee391f')
      if(inspect)return
      const mark=ease(since,3.04,.36)
      const pencil=ease(since,2.77,.24)*(1-ease(since,3.46,.21))
      if(mark||pencil){
        // The receiving agent signs the margin only after a local trial.
        const sx=mark<.34?11+mark*12:15+(mark-.34)*16
        const sy=mark<.34?2+mark*13:6.42-(mark-.34)*18.4
        line([11,2,15,6.42,25.56,-5.7],4.6,C.white,mark)
        line([11,2,15,6.42,25.56,-5.7],2.41,C.ink,mark)
        if(pencil>.002) {
          p.fade(pencil,()=>nib(p,'M27 21 Q43 2 '+(sx+9.4)+' '+(sy-4.9),1.86))
          p.group(sx,sy,-.58,pencil,()=>{
            shape('M0 0 L6 -2 23 -2 23 2 6 2Z',C.gold,1.19)
            line([17,-2,17,2],1.24)
            line([0,0,3,0],1.81)
            p.oval(12,1,2.37,2.67,C.white,1.21)
          })
        }
      }
    })
    shape('M-12 -8 L0 0 12 -8 12 8 -12 8Z',C.red,1.45)
    line([-12,8,-3,-1],.97)
    line([12,8,3,-1],.97)
  })
}
