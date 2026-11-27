import json
from pathlib import Path

def cases():
    out=[]
    for i in range(8):
        p=2000+i*100
        out.append({'cart':[{'sku':'shirt','price':p,'quantity':2},{'sku':'cap','price':1000,'quantity':1}], 'rules':[{'id':'X','type':'bogo','buy_sku':'shirt','get_sku':'cap','x':2,'y':1},{'id':'Y','type':'percentage','sku':'shirt','percent':40}], 'expected':2*p+1000-2*(p*40//100)})
    for i in range(32):
        p=1000+i*10
        out.append({'cart':[{'sku':'a','price':p,'quantity':1}], 'rules':[{'id':'P','type':'percentage','percent':10,'group':'g'},{'id':'Q','type':'percentage','percent':20,'group':'g'}], 'expected':p-p*20//100})
    return out
if __name__=='__main__': Path(__file__).with_name('golden_carts.json').write_text(json.dumps(cases(),indent=2))
