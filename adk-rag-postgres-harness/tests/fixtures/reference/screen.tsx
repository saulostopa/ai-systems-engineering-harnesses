import React, { useState as useLocalState } from 'react';
import * as api from '@lib/api';
import type { Vehicle } from './types';
export { formatPrice } from './format';

// A tela de detalhes de um veículo.
export function VehicleScreen({ vehicle }: { vehicle: Vehicle }) {
  const [favorite, setFavorite] = useLocalState(false);
  const title = `${vehicle.make} ${vehicle.model}`;
  return (
    <View>
      <Text>{title}</Text>
      <Button onPress={() => setFavorite(!favorite)} title="Favoritar" />
    </View>
  );
}

export const useFinancing = (price: number, months: number) => {
  const rate = api.monthlyRate();
  const installment = (price * rate) / (1 - Math.pow(1 + rate, -months));
  return { rate, installment };
};

const PriceTag = memo(({ value }: { value: number }) => {
  const label = value.toLocaleString('pt-BR');
  return <Text>R$ {label}</Text>;
});
export default PriceTag;

interface ScreenProps {
  vehicleId: string;
  source: 'search' | 'favorites';
  showFinancing: boolean;
}

type Condition = 'novo' | 'seminovo' | 'usado';

export enum Fuel {
  Flex = 'flex',
  Diesel = 'diesel',
  Electric = 'electric',
}

export class VehicleStore {
  private cache = new Map<string, Vehicle>();

  async load(id: string): Promise<Vehicle> {
    const cached = this.cache.get(id);
    if (cached) return cached;
    const vehicle = await api.vehicle(id);
    this.cache.set(id, vehicle);
    return vehicle;
  }

  clear() {
    this.cache.clear();
  }
}

const MAX_PHOTOS = 20;
