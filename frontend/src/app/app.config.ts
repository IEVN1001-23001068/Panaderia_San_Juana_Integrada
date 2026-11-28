import { ApplicationConfig, importProvidersFrom, isDevMode } from '@angular/core';
import { provideRouter } from '@angular/router';
import { provideHttpClient } from '@angular/common/http';
import { provideServiceWorker } from '@angular/service-worker';
import {
  LucideAngularModule, ArrowDownRight, ArrowLeft, ArrowRight, ArrowUpRight, BookOpen, Boxes,
  Calculator, Check, ChevronRight, CircleAlert, ClipboardList, Clock3, Croissant,
  Flame, LayoutDashboard, LogOut, Menu, Minus, Package, Plus, Search, ShieldCheck,
  ShoppingBag, Store, Truck, Users, Wallet, Wheat, X,
} from 'lucide-angular';
import { routes } from './app.routes';

export const configuracionApp: ApplicationConfig = {
  providers: [
    provideRouter(routes),
    provideHttpClient(),
    provideServiceWorker('ngsw-worker.js', { enabled: !isDevMode() }),
    importProvidersFrom(LucideAngularModule.pick({
      ArrowDownRight, ArrowLeft, ArrowRight, ArrowUpRight, BookOpen, Boxes, Calculator, Check,
      ChevronRight, CircleAlert, ClipboardList, Clock3, Croissant, Flame, LayoutDashboard, LogOut,
      Menu, Minus, Package, Plus, Search, ShieldCheck, ShoppingBag, Store, Truck, Users, Wallet, Wheat, X,
    })),
  ],
};
