"use client";

import React, { useState } from "react";
import { Car } from "lucide-react";

interface VehiclePhotoProps {
  src?: string;
  modelName: string;
  category?: string;
  className?: string;
  size?: "sm" | "md" | "lg";
}

export const getCarImageUrl = (modelName: string, customSrc?: string): string => {
  const name = modelName.toLowerCase();
  if (name.includes("ertiga")) return "/cars/ertiga_trans.png";
  if (name.includes("dzire")) return "/cars/dzire_trans.png";
  if (name.includes("aura")) return "/cars/aura_trans.png";
  if (name.includes("tigor") || name.includes("ev")) return "/cars/tigor_trans.png";
  if (name.includes("wagon")) return "/cars/wagonr_trans.png";
  
  if (customSrc && customSrc.startsWith("/")) {
    if (customSrc.includes("ertiga")) return "/cars/ertiga_trans.png";
    if (customSrc.includes("dzire")) return "/cars/dzire_trans.png";
    if (customSrc.includes("aura")) return "/cars/aura_trans.png";
    if (customSrc.includes("tigor")) return "/cars/tigor_trans.png";
    if (customSrc.includes("wagon")) return "/cars/wagonr_trans.png";
  }

  return "/cars/dzire_trans.png";
};

export const VehiclePhoto: React.FC<VehiclePhotoProps> = ({
  src,
  modelName,
  category = "Sedan",
  className = "",
  size = "md",
}) => {
  const [imageError, setImageError] = useState(false);
  const imageUrl = getCarImageUrl(modelName, src);

  const containerDimensions = {
    sm: "w-24 h-16",
    md: "w-32 sm:w-40 h-20 sm:h-24",
    lg: "w-full max-w-md h-44 sm:h-56 mx-auto",
  }[size];

  if (imageError) {
    return (
      <div
        className={`${containerDimensions} flex items-center justify-center p-2 rounded-lg bg-[#F7F7F5] border border-[#E2E4E0] text-[#14533C] ${className}`}
      >
        <Car className="h-8 w-8 text-[#14533C]" />
      </div>
    );
  }

  return (
    <div
      className={`relative ${containerDimensions} flex items-center justify-center flex-shrink-0 ${className}`}
      title={`${modelName} — ${category}`}
    >
      <div className="relative w-full h-full flex items-center justify-center">
        <img
          src={imageUrl}
          alt={modelName}
          onError={() => setImageError(true)}
          className="max-h-full max-w-full object-contain"
        />
      </div>
    </div>
  );
};
