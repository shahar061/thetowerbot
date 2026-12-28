import {render,screen} from '@testing-library/react';
import {beforeEach,expect,it,vi} from 'vitest';
import Page from './page';
const {planning}=vi.hoisted(()=>({planning:vi.fn()}));
vi.mock('@/lib/AccountSelection',()=>({useAccountSelection:()=>({loading:false,selected:{key:'worker:A',account_id:'A'}})}));
vi.mock('@/lib/usePlanning',()=>({usePlanning:planning}));
beforeEach(()=>{planning.mockReturnValue({data:{account_id:'A',strategies:[],selected_strategy:{name:'Blender',version:23,applied:true},recommendations:[{id:'labs',category:'labs',priority:1,status:'blocked',title:'Reserve coins for research',reason:'Lab reserve protects this balance.',evidence:['Known wallet'],href:'/labs/'}]},error:null,loading:false,selection:null,setSelection:vi.fn(),refresh:vi.fn()});});
it('shows selected-strategy advice and evidence without execution actions',()=>{
 render(<Page/>);expect(screen.getByText('Assigned · Blender v23')).toBeDefined();
 expect(screen.getByRole('heading',{name:'Reserve coins for research'})).toBeDefined();
 expect(screen.getByText('Known wallet')).toBeDefined();expect(screen.getByRole('link',{name:'Open Labs'})).toHaveAttribute('href','/labs/');
 expect(screen.queryByRole('button',{name:/buy|apply|execute/i})).toBeNull();
});
it('hides mismatched account advice',()=>{
 const state=planning();planning.mockReturnValue({...state,data:{...state.data,account_id:'B'}});
 render(<Page/>);expect(screen.queryByText('Reserve coins for research')).toBeNull();
});

it('carries the exact preview into the Perks editor',()=>{
 const state=planning();planning.mockReturnValue({...state,data:{...state.data,selected_strategy:{id:'other',name:'Other',version:2,applied:false},recommendations:[{id:'perks',category:'perks',priority:1,status:'review',title:'Review perks',reason:'Selected plan',evidence:[],href:'/perks/'}]}});
 render(<Page/>);expect(screen.getByRole('link',{name:'Open Perks'})).toHaveAttribute('href','/perks/?strategy_id=other&strategy_version=2');
});
