import { fireEvent,render,screen } from '@testing-library/react';
import { expect,it,vi } from 'vitest';
import { PlanningHeader } from './PlanningHeader';
import type { AccountPlanning } from '@/lib/planning';
it('distinguishes assigned selection from an immutable preview',()=>{
 const change=vi.fn();const data={strategies:[{id:'farm',name:'Farm',latest_version:2,versions:[1,2]}],selected_strategy:{name:'Farm',version:1,applied:false}} as AccountPlanning;
 render(<PlanningHeader title="Planner" description="Advice" data={data} selection={{id:'farm',version:1}} onSelection={change} refresh={vi.fn()}/>);
 expect(screen.getByText(/Preview · Farm v1/)).toBeDefined();
 fireEvent.change(screen.getByRole('combobox',{name:'Strategy version'}),{target:{value:'assigned'}});
 expect(change).toHaveBeenCalledWith(null);
});
