/** Backend stock.value_of kabi yarim so‘mni eng yaqin juft butun songa yaxlitlaydi. */
export function batchValue(qty: number, unitCost: number): number {
  const value = qty * unitCost;
  const low = Math.floor(value);
  return value - low === 0.5 && low % 2 === 0 ? low : Math.round(value);
}

export function batchDifference(current: number, change: number, unitCost: number): number {
  return batchValue(current + change, unitCost) - batchValue(current, unitCost);
}
